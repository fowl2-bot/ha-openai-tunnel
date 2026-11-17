// HAOS adapter for Arrsenal's MIT-licensed, API-only internal/wire package.
// Compiled within pinned Arrsenal source (Go internal import restriction).
// No Docker, Supervisor API, or network management privileges are required.
package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/Haroutio/arrsenal/internal/wire"
)

const (
	credentialDir = "/data/internal"
	loopback = "127.0.0.1"
	jellyfinURL = "http://127.0.0.1:8096"
)

// The experimental HA SSO image binds qBittorrent's bypass-enabled WebUI
// strictly to loopback :8081; the native :8080 port is denied externally.
// The published image keeps its original :8080 login-protected API unchanged.
func seerrPort() int {
    if os.Getenv("MEDIA_STACK_SSO_PROTOTYPE") == "true" {
        return 5056
    }
    return 5055
}

// Prowlarr applications validate indexer URLs using their native API and
// indexer root paths. Public SSO proxy ports intentionally reject those
// paths, so internal stack services must use Prowlarr's loopback backend.
func prowlarrPort() int {
    if os.Getenv("MEDIA_STACK_SSO_PROTOTYPE") == "true" {
        return 9697
    }
    return 9696
}

func qbitPort() int {
    if os.Getenv("MEDIA_STACK_SSO_PROTOTYPE") == "true" {
        return 8081
    }
    return 8080
}

type arrApp struct {
	name string
	slug string
	port int
	root string
	category string
}

var managed = []arrApp{
	{"Sonarr", "sonarr", 8989, "/media/media-stack/tv", "tv"},
	{"Radarr", "radarr", 7878, "/media/media-stack/movies", "movies"},
}

func readCredential(name string) (string, error) {
	path := filepath.Join(credentialDir, name)
	raw, err := os.ReadFile(path)
	if err != nil {
		return "", fmt.Errorf("runtime credential %s unavailable: %w", name, err)
	}
	value := strings.TrimSpace(string(raw))
	if len(value) < 20 {
		return "", fmt.Errorf("invalid credential format for %s", name)
	}
	return value, nil
}

func plan() {
	fmt.Println("Read-only media stack provisioning plan (zero API calls, no secrets read):")
	for _, app := range managed {
		fmt.Printf("  %s: create root %s, Prowlarr application, qBittorrent %s download client\n",
			app.name, app.root, app.category)
	}
	fmt.Println("  qBittorrent: create tv and movies categories on the shared media filesystem")
	fmt.Println("  Jellyfin: ONLY if positively confirmed fresh, create admin and Movies/Shows libraries")
	fmt.Println("  Seerr: ONLY if uninitialized, connect Jellyfin and both *arr services")
	fmt.Println("  No existing named resources are overwritten or deleted.")
}

type reporter struct {
	failed []string
}

func (r *reporter) emit(result wire.Result) {
	fmt.Println(wire.RenderLine(result))
	if result.Outcome == wire.OutcomeFailed {
		r.failed = append(r.failed, result.Connection)
	}
}

func (r *reporter) emitAll(results []wire.Result) {
	for _, result := range results {
		r.emit(result)
	}
}

func qualityProfile(ctx context.Context, client *wire.Client) (int, string, error) {
	var profiles []struct {
		ID int `json:"id"`
		Name string `json:"name"`
	}
	if err := client.GetJSON(ctx, "/api/v3/qualityprofile", &profiles); err != nil {
		return 0, "", err
	}
	if len(profiles) == 0 {
		return 0, "", errors.New("no quality profiles available yet")
	}
	// Prefer a moderate default. The matching profile varies by app version.
	for _, preferred := range []string{"HD-1080p", "WEB-1080p", "Any"} {
		for _, p := range profiles {
			if p.ID > 0 && strings.EqualFold(preferred, p.Name) {
				return p.ID, p.Name, nil
			}
		}
	}
	for _, p := range profiles {
		if p.ID > 0 {
			return p.ID, p.Name, nil
		}
	}
	return 0, "", errors.New("all quality profile IDs invalid")
}

func apply(ctx context.Context) error {
	report := &reporter{}
	prowlarrKey, err := readCredential("prowlarr.key")
	if err != nil { return err }
	qbitPassword, err := readCredential("qbittorrent.password")
	if err != nil { return err }
	jellyfinPassword, err := readCredential("jellyfin.admin-password")
	if err != nil { return err }

	// All processes share one network namespace. No Compose service names,
	// Docker socket, host network or published ports are used.
	prowlarrBase := fmt.Sprintf("http://%s:%d", loopback, prowlarrPort())
	prowlarr := wire.NewClient(prowlarrBase, prowlarrKey, "X-Api-Key")
	qbit, qbitErr := wire.NewQBitSession(ctx,
        fmt.Sprintf("http://%s:%d", loopback, qbitPort()), "admin", qbitPassword)
	if qbitErr != nil {
		report.failed = append(report.failed, "qBittorrent login")
		fmt.Fprintf(os.Stderr, "qBittorrent login not ready: %v\n", qbitErr)
	} else {
		for _, a := range managed {
			report.emit(wire.EnsureQBitCategory(ctx, qbit, a.category,
				"/media/media-stack/downloads/"+a.category))
		}
	}

	var sonarr, radarr *wire.SeerrArr
	for _, a := range managed {
		key, err := readCredential(a.slug + ".key")
		if err != nil {
			report.failed = append(report.failed, a.name+" credential")
			fmt.Fprintln(os.Stderr, err)
			continue
		}
		address := fmt.Sprintf("http://%s:%d", loopback, a.port)
		client := wire.NewClient(address, key, "X-Api-Key")
		report.emit(wire.EnsureRootFolder(ctx, client, "/api/v3", a.name, a.root))
		// Prowlarr can echo the connected app's key in validation errors;
		// ensure Arrsenal's redactor knows that secondary credential.
		prowlarr.WithRedaction(key)
		report.emit(wire.EnsureApplication(ctx, prowlarr, wire.ArrTarget{
			Name: a.name, Implementation: a.name,
			URL: address, APIKey: key, ProwlarrURL: prowlarrBase,
		}))
		if qbitErr == nil {
			report.emit(wire.EnsureDownloadClient(ctx, client, wire.DownloadClientTarget{
				ArrName: a.name, APIBase: "/api/v3",
				ClientName: "qBittorrent", Implementation: "QBittorrent",
				Host: loopback, Port: qbitPort(), Category: a.category,
				Username: "admin", Password: qbitPassword,
			}))
		}

		id, profileName, err := qualityProfile(ctx, client)
		if err != nil {
			report.failed = append(report.failed, a.name+" quality profile")
			fmt.Fprintf(os.Stderr, "%s quality profile unavailable: %v\n", a.name, err)
			continue
		}
		target := &wire.SeerrArr{
			Name: a.name, Host: loopback, Port: a.port,
			APIKey: key, ProfileID: id, ProfileName: profileName,
			RootFolder: a.root,
		}
		if a.slug == "sonarr" { sonarr = target } else { radarr = target }
	}

	// Arrsenal positively verifies a brand-new Jellyfin setup before invoking
	// its startup wizard. Existing installations are deliberately left alone.
	jellyfinResults, _ := wire.EnsureJellyfin(ctx, wire.JellyfinTarget{
		URL: jellyfinURL,
		AdminUser: "admin",
		AdminPass: jellyfinPassword,
		Libraries: []wire.JellyfinLibrary{
			{Name: "Movies", CollectionType: "movies", Path: "/media/media-stack/movies"},
			{Name: "Shows", CollectionType: "tvshows", Path: "/media/media-stack/tv"},
		},
	})
	report.emitAll(jellyfinResults)

	// A failed Jellyfin setup must not trigger Seerr's first-run login with
	// an account that may not exist.
	jellyfinOK := len(jellyfinResults) > 0
	for _, result := range jellyfinResults {
		if result.Outcome == wire.OutcomeFailed { jellyfinOK = false }
	}
	if jellyfinOK {
		seerrResults := wire.EnsureSeerr(ctx, wire.SeerrTarget{
			URL: fmt.Sprintf("http://127.0.0.1:%d", seerrPort()),
            HostAccessURL: fmt.Sprintf("http://127.0.0.1:%d", seerrPort()),
			ServerType: "jellyfin", ServerHost: loopback, ServerPort: 8096,
			AdminUser: "admin", AdminPass: jellyfinPassword,
			Sonarr: sonarr, Radarr: radarr,
		})
		report.emitAll(seerrResults)
		for _, result := range seerrResults {
			if result.Outcome == wire.OutcomeManual {
				report.failed = append(report.failed, "Seerr onboarding needs manual completion")
			}
		}
	} else {
		fmt.Fprintln(os.Stderr, "Seerr onboarding deferred: Jellyfin setup could not be confirmed")
		report.failed = append(report.failed, "Seerr onboarding deferred")
	}

	if len(report.failed) > 0 {
		return fmt.Errorf("%d provisioning steps need attention (inspect redacted status lines)", len(report.failed))
	}
	fmt.Println("Media stack connections and onboarding completed")
	return nil
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--plan" { plan(); return }
	if len(os.Args) != 2 || os.Args[1] != "--apply" || os.Getenv("MEDIA_WIRING_APPLY") != "true" {
		fmt.Fprintln(os.Stderr, "Safe by default: --plan, or MEDIA_WIRING_APPLY=true together with --apply")
		os.Exit(2)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	if err := apply(ctx); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
