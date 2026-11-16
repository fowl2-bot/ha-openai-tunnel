// This HAOS adapter is compiled inside Arrsenal's pinned upstream Go module,
// so its internal/wire package can be reused without copying or forking it.
// Arrsenal: https://github.com/Haroutio/arrsenal (MIT license).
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

const internal = "/data/internal"
const prowlarrURL = "http://127.0.0.1:9696"
const qbitPort = 8080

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

func readCredential(name string) (string,error) {
  file := filepath.Join(internal,name)
  b,err:=os.ReadFile(file)
  if err!=nil { return "",fmt.Errorf("credential %q is not available: %w",name,err) }
  value:=strings.TrimSpace(string(b))
  if len(value)<20 {return "",fmt.Errorf("credential %q is unexpectedly short",name)}
  return value,nil
}

func plan() {
  fmt.Println("Read-only HAOS media wiring plan (no API requests or credential reads)")
  for _,a:=range managed {
    fmt.Printf("%s on localhost:%d: add root %s, Prowlarr application and qBittorrent %s client\n",
      a.name,a.port,a.root,a.category)
  }
  fmt.Println("All writes are additive; existing named resources must be preserved.")
}

func run(ctx context.Context) error {
  prowlarrKey,err:=readCredential("prowlarr.key")
  if err!=nil{return err}
  qbitPassword,err:=readCredential("qbittorrent.password")
  if err!=nil{return err}
  prowlarr:=wire.NewClient(prowlarrURL,prowlarrKey,"X-Api-Key")

  failures:=[]string{}
  record:=func(result wire.Result) {
    fmt.Println(wire.RenderLine(result))
    if result.Outcome==wire.OutcomeFailed {failures=append(failures,result.Connection)}
  }

  for _,a:=range managed {
    key,err:=readCredential(a.slug+".key")
    if err!=nil {
      failures=append(failures,a.name+" credentials")
      fmt.Fprintln(os.Stderr,err)
      continue
    }
    access:=fmt.Sprintf("http://127.0.0.1:%d",a.port)
    c:=wire.NewClient(access,key,"X-Api-Key")
    record(wire.EnsureRootFolder(ctx,c,"/api/v3",a.name,a.root))
    record(wire.EnsureApplication(ctx,prowlarr,wire.ArrTarget{
      Name:a.name,Implementation:a.name,URL:access,APIKey:key,ProwlarrURL:prowlarrURL,
    }))
    record(wire.EnsureDownloadClient(ctx,c,wire.DownloadClientTarget{
      ArrName:a.name,APIBase:"/api/v3",ClientName:"qBittorrent",
      Implementation:"QBittorrent",Host:"127.0.0.1",Port:qbitPort,
      Category:a.category,Username:"admin",Password:qbitPassword,
    }))
  }
  if len(failures)>0 {return fmt.Errorf("%d HAOS media wiring operations failed (check redacted result summary)",len(failures))}
  return nil
}

func main() {
  if len(os.Args)==2 && os.Args[1]=="--plan" {plan();return}
  if len(os.Args)!=2 || os.Args[1]!="--apply" || os.Getenv("MEDIA_WIRING_APPLY")!="true" {
    fmt.Fprintln(os.Stderr,"Safe by default: pass --plan, or explicitly opt in with MEDIA_WIRING_APPLY=true and --apply.")
    os.Exit(2)
  }
  ctx,cancel:=context.WithTimeout(context.Background(),3*time.Minute)
  defer cancel()
  if err:=run(ctx);err!=nil {
    if !errors.Is(err,context.Canceled) {fmt.Fprintln(os.Stderr,err)}
    os.Exit(1)
  }
}
