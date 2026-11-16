#!/usr/bin/env python3
"""Port Arrsenal Seerr library onboarding to Seerr >= 3.5.

Upstream Seerr v3.5.0 removed mutation-on-GET for library syncing/enabling.
Use POST /library/sync and PUT /library/{id} with {"enabled": true}.
This is a narrow, fail-closed patch of pinned Arrsenal, pending upstream adoption.
https://github.com/seerr-team/seerr/releases/tag/v3.5.0
"""
from pathlib import Path
import sys

SOURCE_OLD = '''\
	if err := c.GetJSON(ctx, "/api/v1/settings/jellyfin/library?sync=true", &libs); err != nil {
		return manual(results, "the library sync", err)
	}
	if len(libs) > 0 {
		ids := make([]string, len(libs))
		for i, l := range libs {
			ids[i] = l.ID
		}
		if err := c.GetJSON(ctx, "/api/v1/settings/jellyfin/library?enable="+strings.Join(ids, ","), &libs); err != nil {
			return manual(results, "enabling the libraries", err)
		}
	}
'''
SOURCE_NEW = '''\
	if err := c.PostJSON(ctx, "/api/v1/settings/jellyfin/library/sync", nil, &libs); err != nil {
		return manual(results, "the library sync", err)
	}
	for _, l := range libs {
		if l.Enabled {
			continue
		}
		if err := c.PutJSON(ctx, "/api/v1/settings/jellyfin/library/"+url.PathEscape(l.ID),
			map[string]bool{"enabled": true}, nil); err != nil {
			return manual(results, "enabling library "+l.Name, err)
		}
	}
'''

TEST_OLD = '''\
	mux.HandleFunc("GET /api/v1/settings/jellyfin/library", func(w http.ResponseWriter, r *http.Request) {
		record(r)
		if c, err := r.Cookie("connect.sid"); err != nil || c.Value != "session" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		if enable := r.URL.Query().Get("enable"); enable != "" {
			f.enabled = enable
		}
		_ = json.NewEncoder(w).Encode([]map[string]any{
			{"id": "lib-movies", "name": "Movies", "enabled": f.enabled != ""},
			{"id": "lib-shows", "name": "Shows", "enabled": f.enabled != ""},
		})
	})
'''
TEST_NEW = '''\
	mux.HandleFunc("POST /api/v1/settings/jellyfin/library/sync", func(w http.ResponseWriter, r *http.Request) {
		record(r)
		if c, err := r.Cookie("connect.sid"); err != nil || c.Value != "session" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		_ = json.NewEncoder(w).Encode([]map[string]any{
			{"id": "lib-movies", "name": "Movies", "enabled": strings.Contains(f.enabled, "lib-movies")},
			{"id": "lib-shows", "name": "Shows", "enabled": strings.Contains(f.enabled, "lib-shows")},
		})
	})
	mux.HandleFunc("PUT /api/v1/settings/jellyfin/library/{id}", func(w http.ResponseWriter, r *http.Request) {
		record(r)
		if c, err := r.Cookie("connect.sid"); err != nil || c.Value != "session" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		var body struct { Enabled bool `json:"enabled"` }
		if json.NewDecoder(r.Body).Decode(&body) != nil || !body.Enabled {
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		if f.enabled != "" {
			f.enabled += ","
		}
		f.enabled += r.PathValue("id")
		_ = json.NewEncoder(w).Encode(map[string]any{"enabled": true})
	})
'''

def replace_exact(source: str, old: str, new: str, what: str) -> str:
    if source.count(old) != 1:
        raise ValueError(f"Expected one {what} block in pinned Arrsenal (got {source.count(old)})")
    return source.replace(old, new)

def main() -> None:
    if len(sys.argv) not in (2, 3):
        raise SystemExit("Usage: patch_seerr35.py jellyseerr.go [jellyseerr_test.go]")
    path = Path(sys.argv[1])
    source = path.read_text(encoding="utf-8")
    source = replace_exact(source, SOURCE_OLD, SOURCE_NEW, "legacy Seerr libraries")
    source = replace_exact(source, '"fmt"\n\t"strings"', '"fmt"\n\t"net/url"\n\t"strings"', "Go imports")
    path.write_text(source, encoding="utf-8")
    if len(sys.argv) == 3:
        test_path = Path(sys.argv[2])
        test = test_path.read_text(encoding="utf-8")
        test = replace_exact(test, TEST_OLD, TEST_NEW, "mock Seerr libraries")
        test_path.write_text(test, encoding="utf-8")
    print("Applied Seerr >=3.5 library POST/PUT compatibility patch")

if __name__ == "__main__":
    main()
