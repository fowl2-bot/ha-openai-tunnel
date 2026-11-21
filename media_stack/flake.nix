{
  description = "Single-image Supervisor-managed media stack, without systemd";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      inherit (pkgs) lib;

      # Arrsenal's HTTP provisioning logic is a reusable MIT-licensed Go
      # package. We build only our adapter inside its pinned source tree:
      # no Docker/Compose/host-control binaries or services are included.
      haosWire = pkgs.buildGoModule {
        pname = "haos-media-wire";
        version = "0.1.0";
        src = pkgs.fetchFromGitHub {
          owner = "Haroutio";
          repo = "arrsenal";
          rev = "76651e4078f8c9b6117fdc7337b4df644ae1ba15";
          hash = "sha256-CiLoUDK/5ACGlCywWg4JU389PopN6itydVrjEf8Eop4=";
        };
        vendorHash = "sha256-IQRGqkFIFro4ynIV7zT85VdL29MvhydVyg9iuCPnalg=";
        postPatch = ''
          mkdir -p cmd/haos-wire
          cp ${./arrsenal-adapter/main.go} cmd/haos-wire/main.go
          ${pkgs.python3}/bin/python3 ${./arrsenal-adapter/patch_jellyfin12.py} internal/wire/jellyfin.go
          ${pkgs.python3}/bin/python3 ${./arrsenal-adapter/patch_seerr35.py} internal/wire/jellyseerr.go
        '';
        subPackages = [ "cmd/haos-wire" ];
        doCheck = false; # Upstream Go tests run independently in CI.
        meta.license = lib.licenses.mit;
      };

      mkService = name: body:
        pkgs.writeShellScriptBin "media-stack-run-${name}" ''
          set -eu
          export HOME=/data/${name}
          export XDG_CONFIG_HOME=/data/${name}
          export DOTNET_CLI_HOME=/data/${name}
          ${body}
        '';

      arrService = name: exe:
        mkService name ''
          export ${lib.toUpper name}__AUTH__APIKEY="$(
            ${pkgs.coreutils}/bin/cat /data/internal/${name}.key
          )"
          export ${lib.toUpper name}__AUTH__METHOD=Forms
          export ${lib.toUpper name}__AUTH__REQUIRED=Enabled
          exec ${pkgs.runit}/bin/chpst -u ${name}:media ${exe} \
            -nobrowser -data=/data/${name}
        '';

      sonarrRun = arrService "sonarr" (lib.getExe pkgs.sonarr);
      # CI-only HA ingress prototype: three Servarr UIs remain reachable only
      # on container loopback; public ports carry authenticated APIs only.
      arrSsoRun = name: exe: internalPort:
        mkService name ''
          export ${lib.toUpper name}__SERVER__PORT=${toString internalPort}
          export ${lib.toUpper name}__SERVER__BINDADDRESS=127.0.0.1
          export ${lib.toUpper name}__AUTH__METHOD=External
          export ${lib.toUpper name}__AUTH__REQUIRED=Enabled
          export ${lib.toUpper name}__AUTH__APIKEY="$(
            ${pkgs.coreutils}/bin/cat /data/internal/${name}.key
          )"
          exec ${pkgs.runit}/bin/chpst -u ${name}:media ${exe} \
            -nobrowser -data=/data/${name}
        '';
      sonarrSsoRun = arrSsoRun "sonarr" (lib.getExe pkgs.sonarr) 8990;
      radarrSsoRun = arrSsoRun "radarr" "${pkgs.radarr}/bin/Radarr" 7879;
      prowlarrSsoRun = arrSsoRun "prowlarr" (lib.getExe pkgs.prowlarr) 9697;
      radarrRun = arrService "radarr" "${pkgs.radarr}/bin/Radarr";
      prowlarrRun = arrService "prowlarr" (lib.getExe pkgs.prowlarr);

      # Only the isolated preview includes pinned Jellyfin server plugins.
      # The official catalog's MD5 is not sufficient: fetchurl checks the
      # recorded SHA256 during Nix build. No network fetch occurs at startup.
      pluginDefinitions = builtins.fromJSON (builtins.readFile ./plugins/manifest.json);
      pinnedPluginManifest = pkgs.writeText "media-stack-pinned-jellyfin-plugins.json"
        (builtins.toJSON (pluginDefinitions // {
          plugins = map (plugin: plugin // {
            archive = if plugin.slug == "jellyfin-enhanced" then
              "${./plugins/vendor/je-server-only-12.16.0.0.zip}"
            else if plugin.slug == "theintrodb" then
              "${./plugins/vendor/theintrodb-safe-1.3.1.0.zip}"
            else "${pkgs.fetchurl { inherit (plugin) url; sha256 = plugin.sha256; }}";
          }) pluginDefinitions.plugins;
        }));
      pluginManager = pkgs.writeShellScriptBin "media-stack-plugins" ''
        exec ${pkgs.python3}/bin/python3 ${./plugins/runtime.py} "$@"
      '';

      # This opt-in server-only JE build is source-attested. Sealing the
      # Jellyfin-owned XML happens *before runit*, never after its first HTTP
      # response. The patched assembly has no browser injection registrations.
      # 2.3's exact-library onboarding runs with root-only Supervisor
      # options; no other service receives provider secrets or admin token.
      subtitleOnboarding = pkgs.writeShellScriptBin "media-stack-subtitle-onboarding" ''
        exec ${pkgs.python3}/bin/python3 ${./experiments/subtitles/onboarding.py} "$@"
      '';

      jePreboot = pkgs.writeShellScriptBin "media-stack-je-preboot" ''
        exec ${pkgs.python3}/bin/python3 ${./sso/experience}/preboot.py "$@"
      '';
      jeConfigure = pkgs.writeShellScriptBin "media-stack-je-configure" ''
        exec ${pkgs.python3}/bin/python3 ${./sso/experience}/je_seerr.py \
          --jellyfin-admin-password-file /data/internal/jellyfin.admin-password \
          --seerr-key-file /data/internal/seerr.key \
          --apply-preview
      '';

      seerrKeySetup = pkgs.writeShellScriptBin "media-stack-seerr-key" ''
        exec ${pkgs.python3}/bin/python3 ${./plugins/seerr_key.py}
      '';

      jellyfinRun = mkService "jellyfin" ''
        exec ${pkgs.runit}/bin/chpst -u jellyfin:media \
          ${lib.getExe pkgs.jellyfin} \
          --datadir /data/jellyfin \
          --configdir /data/jellyfin/config \
          --cachedir /data/jellyfin/cache \
          --logdir /data/jellyfin/log
      '';

      qbittorrentRun = mkService "qbittorrent" ''
        exec ${pkgs.runit}/bin/chpst -u qbittorrent:media \
          ${lib.getExe pkgs.qbittorrent-nox} \
          --profile=/data/qbittorrent --webui-port=8080 \
          --confirm-legal-notice
      '';

      qbittorrentSsoRun = mkService "qbittorrent" ''
        exec ${pkgs.runit}/bin/chpst -u qbittorrent:media \
          ${lib.getExe pkgs.qbittorrent-nox} \
          --profile=/data/qbittorrent --webui-port=8081 \
          --confirm-legal-notice
      '';

      seerrRun = mkService "seerr" ''
        export NODE_ENV=production
        export CONFIG_DIRECTORY=/data/seerr
        export PORT=5055
        exec ${pkgs.runit}/bin/chpst -u seerr:media ${lib.getExe pkgs.seerr}
      '';

      seerrSsoRun = mkService "seerr" ''
        export NODE_ENV=production
        export CONFIG_DIRECTORY=/data/seerr
        # Seerr 3.5 binds via process.env.HOST, not HOSTNAME.
        # HOSTNAME was ignored and exposed a passwordless backend on Docker!
        export HOST=127.0.0.1
        export PORT=5056
        exec ${pkgs.runit}/bin/chpst -u seerr:media ${lib.getExe pkgs.seerr}
      '';

      dashboardRun = mkService "dashboard" ''
        exec ${pkgs.runit}/bin/chpst -u dashboard:dashboard \
          ${pkgs.python3}/bin/python3 ${./dashboard.py}
      '';
      dashboardSsoRun = mkService "dashboard" ''
        export MEDIA_STACK_DASHBOARD_PORT=8100
        export MEDIA_STACK_INGRESS_ALLOWED_NETWORKS=127.0.0.1/32
        export MEDIA_STACK_SONARR_INGRESS=true
        exec ${pkgs.runit}/bin/chpst -u dashboard:dashboard \
          ${pkgs.python3}/bin/python3 ${./dashboard.py}
      '';

      arrProxy = [
        { name = "sonarr"; externalPort = 8989; internalPort = 8990; }
        { name = "radarr"; externalPort = 7878; internalPort = 7879; }
        { name = "prowlarr"; externalPort = 9696; internalPort = 9697; }
      ];
      renderProxyTemplate = path: arr:
        builtins.replaceStrings
          [ "@NAME@" "@EXTERNAL_PORT@" "@INTERNAL_PORT@" ]
          [ arr.name (toString arr.externalPort) (toString arr.internalPort) ]
          (builtins.readFile path);
      ssoNginxConfig = pkgs.writeText "media-stack-sso-nginx.conf"
        (builtins.replaceStrings
          [ "@NGINX_MIME_TYPES@" "@ARR_INGRESS_LOCATIONS@" "@ARR_API_SERVERS@" "@QBIT_INGRESS_LOCATION@" "@SEERR_INGRESS_LOCATION@" "@JELLYFIN_INGRESS_LOCATION@" ]
          [ "${pkgs.nginx}/conf/mime.types"
            (lib.concatMapStringsSep "\n" (renderProxyTemplate ./sso/arr-ingress.conf) arrProxy)
            (lib.concatMapStringsSep "\n" (renderProxyTemplate ./sso/arr-api.conf) arrProxy)
            (builtins.readFile ./sso/qbittorrent-ingress.conf)
            (builtins.readFile ./sso/seerr-ingress.conf)
            (builtins.readFile ./sso/jellyfin-ingress.conf)
          ] (builtins.readFile ./sso/nginx.conf));
      qbitSsoSetup = pkgs.writeShellScriptBin "media-stack-qbittorrent-sso" ''
        exec ${pkgs.python3}/bin/python3 ${./sso/qbittorrent-local.py}
      '';
      seerrBrokerRun = pkgs.writeShellScriptBin "media-stack-run-seerr-login" ''
        exec ${pkgs.python3}/bin/python3 ${./sso/seerr-login.py}
      '';
      jellyfinViewerSetup = pkgs.writeShellScriptBin "media-stack-jellyfin-viewer" ''
        exec ${pkgs.python3}/bin/python3 ${./sso/jellyfin-viewer.py}
      '';
      jellyfinBooksSetup = pkgs.writeShellScriptBin "media-stack-jellyfin-books" ''
        exec ${pkgs.python3}/bin/python3 ${./books/provision.py}
      '';
      jellyfinBrokerRun = pkgs.writeShellScriptBin "media-stack-run-jellyfin-login" ''
        exec ${pkgs.python3}/bin/python3 ${./sso/jellyfin-login.py}
      '';
      ssoProxyRun = pkgs.writeShellScriptBin "media-stack-run-proxy" ''
        exec ${pkgs.nginx}/bin/nginx -c ${ssoNginxConfig} -g 'daemon off;'
      '';

      bootstrap = pkgs.writeShellScriptBin "media-stack-bootstrap" ''
        exec ${pkgs.python3}/bin/python3 ${./bootstrap.py}
      '';

      configurator = pkgs.writeShellScriptBin "media-stack-configure" ''
        exec ${pkgs.python3}/bin/python3 ${./configure.py}
      '';

      overview = pkgs.writeShellScriptBin "media-stack-overview" ''
        exec ${pkgs.python3}/bin/python3 ${./overview.py} "$@"
      '';

      launcher = ssoPrototype: pkgs.writeShellScriptBin "media-stack-start" ''
        set -eu
        umask 0027
        ${bootstrap}/bin/media-stack-bootstrap
        ${lib.optionalString ssoPrototype ''
          # Before any Jellyfin plugin starts, reject missing intro allowlists
          # and malformed credential/metadata options without side effects.
          ${subtitleOnboarding}/bin/media-stack-subtitle-onboarding --validate-options
          # Fail closed before starting Jellyfin; only the SSO preview gets
          # plugin artifacts and their additional Nix store closure.
          MEDIA_STACK_PLUGIN_BUNDLES=${pinnedPluginManifest} \
            ${pluginManager}/bin/media-stack-plugins apply
          if ${pkgs.python3}/bin/python3 ${./plugins/selected.py} jellyfin-enhanced; then
            # Jellyfin 12 silently restores unsafe defaults on malformed XML.
            # Never start its process unless the sealed private XML is valid.
            if [ ! -e /data/jellyfin/plugins/configurations ]; then
              ${pkgs.coreutils}/bin/install -d -m 0700 -o 2105 -g 2100 \
                /data/jellyfin/plugins/configurations
            fi
            ${jePreboot}/bin/media-stack-je-preboot \
              /data/jellyfin/plugins/configurations \
              --apply-preview --verify --owner-uid 2105 --owner-gid 2100
          fi
        ''}
        if [ "''${MEDIA_STACK_SSO_PROTOTYPE:-false}" = true ]; then
          ${qbitSsoSetup}/bin/media-stack-qbittorrent-sso
        fi
        # The mapped volume can exist but have user-controlled permissions.
        # Test as the actual non-root service accounts before accepting writes.
        for spec in qbittorrent:downloads sonarr:tv radarr:movies; do
          name="''${spec%%:*}"
          folder="''${spec#*:}"
          if ! ${pkgs.runit}/bin/chpst -u "$name:media" \
              ${pkgs.coreutils}/bin/test -w "/media/media-stack/$folder"; then
            echo "Media directory /media/media-stack/$folder is not writable by $name; refusing startup" >&2
            exit 1
          fi
        done
        ${pkgs.runit}/bin/runsvdir /etc/service &
        supervisor=$!
        ${configurator}/bin/media-stack-configure &
        provisioner=$!
        ${overview}/bin/media-stack-overview &
        overview_pid=$!
        stop() {
          trap - INT TERM
          kill "$overview_pid" 2>/dev/null || true
          wait "$overview_pid" 2>/dev/null || true
          kill "$provisioner" 2>/dev/null || true
          wait "$provisioner" 2>/dev/null || true
          for svc in jellyfin-login seerr-login proxy dashboard seerr jellyfin sonarr radarr prowlarr qbittorrent; do
            ${pkgs.runit}/bin/sv -w 15 down "/etc/service/$svc" || true
          done
          kill "$supervisor" 2>/dev/null || true
          wait "$supervisor" || true
        }
        trap 'stop; exit 0' INT TERM
        wait "$supervisor"
      '';

      services = {
        inherit sonarrRun radarrRun prowlarrRun
          jellyfinRun qbittorrentRun seerrRun dashboardRun;
      };

      # A second image is built only in CI; the published HAOS manifest still
      # points to the original image. No half-configured SSO reaches HAOS.
      mkImage = ssoPrototype: pkgs.dockerTools.buildLayeredImage {
        name = "haos-media-stack";
        tag = if ssoPrototype then "sso-ci" else "ci";

        contents = [
          pkgs.sonarr pkgs.radarr pkgs.prowlarr
          pkgs.jellyfin pkgs.seerr pkgs.qbittorrent-nox
          pkgs.runit pkgs.tini pkgs.python3 pkgs.coreutils
          haosWire
          pkgs.bash pkgs.cacert pkgs.tzdata pkgs.dockerTools.binSh
          (if ssoPrototype then sonarrSsoRun else sonarrRun)
          (if ssoPrototype then radarrSsoRun else radarrRun)
          (if ssoPrototype then prowlarrSsoRun else prowlarrRun)
          jellyfinRun (if ssoPrototype then qbittorrentSsoRun else qbittorrentRun)
          (if ssoPrototype then seerrSsoRun else seerrRun)
          (if ssoPrototype then dashboardSsoRun else dashboardRun)
          bootstrap configurator overview (launcher ssoPrototype)
        ] ++ lib.optionals ssoPrototype [
          pkgs.nginx ssoProxyRun seerrBrokerRun jellyfinBrokerRun jellyfinViewerSetup
          pluginManager seerrKeySetup jePreboot jeConfigure jellyfinBooksSetup subtitleOnboarding
        ];

        extraCommands = ''
          mkdir -p etc/service data tmp run media/media-stack var/empty
          mkdir -p usr/share/licenses/media-stack
          cp ${./licenses/Arrsenal-MIT.txt} usr/share/licenses/media-stack/Arrsenal-MIT.txt
          chmod 1777 tmp
          for name in sonarr radarr prowlarr jellyfin qbittorrent seerr dashboard; do
            mkdir -p "etc/service/$name"
          done
          ln -s ${if ssoPrototype then sonarrSsoRun else sonarrRun}/bin/media-stack-run-sonarr etc/service/sonarr/run
          ln -s ${if ssoPrototype then radarrSsoRun else radarrRun}/bin/media-stack-run-radarr etc/service/radarr/run
          ln -s ${if ssoPrototype then prowlarrSsoRun else prowlarrRun}/bin/media-stack-run-prowlarr etc/service/prowlarr/run
          ln -s ${jellyfinRun}/bin/media-stack-run-jellyfin etc/service/jellyfin/run
          ln -s ${if ssoPrototype then qbittorrentSsoRun else qbittorrentRun}/bin/media-stack-run-qbittorrent etc/service/qbittorrent/run
          ln -s ${if ssoPrototype then seerrSsoRun else seerrRun}/bin/media-stack-run-seerr etc/service/seerr/run
          ln -s ${if ssoPrototype then dashboardSsoRun else dashboardRun}/bin/media-stack-run-dashboard etc/service/dashboard/run
          ${lib.optionalString ssoPrototype ''
            mkdir -p etc/service/proxy
            ln -s ${ssoProxyRun}/bin/media-stack-run-proxy etc/service/proxy/run
            mkdir -p etc/service/seerr-login
            ln -s ${seerrBrokerRun}/bin/media-stack-run-seerr-login etc/service/seerr-login/run
            mkdir -p etc/service/jellyfin-login
            ln -s ${jellyfinBrokerRun}/bin/media-stack-run-jellyfin-login etc/service/jellyfin-login/run
          ''}

          cat > etc/passwd <<'EOF'
          root:x:0:0:root:/root:/bin/sh
          sonarr:x:2101:2100:Sonarr:/data/sonarr:/bin/sh
          radarr:x:2102:2100:Radarr:/data/radarr:/bin/sh
          prowlarr:x:2103:2100:Prowlarr:/data/prowlarr:/bin/sh
          qbittorrent:x:2104:2100:qBittorrent:/data/qbittorrent:/bin/sh
          jellyfin:x:2105:2100:Jellyfin:/data/jellyfin:/bin/sh
          seerr:x:2106:2100:Seerr:/data/seerr:/bin/sh
          dashboard:x:2107:2107:Dashboard:/data/dashboard:/bin/sh
          proxy:x:2108:2108:Reverse proxy:/var/empty:/bin/sh
          EOF
          cat > etc/group <<'EOF'
          root:x:0:
          media:x:2100:sonarr,radarr,prowlarr,qbittorrent,jellyfin,seerr
          dashboard:x:2107:
          proxy:x:2108:
          EOF
        '';

        config = {
          Entrypoint = [
            "${pkgs.tini}/bin/tini" "--" "${launcher ssoPrototype}/bin/media-stack-start"
          ];
          Env = [
            "TZ=UTC"
            "TZDIR=${pkgs.tzdata}/share/zoneinfo"
            "LANG=C.UTF-8"
            "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
            "PATH=${lib.makeBinPath [ pkgs.coreutils pkgs.runit pkgs.python3 pkgs.bash ]}"
            "SONARR__UPDATE__MECHANISM=external"
            "RADARR__UPDATE__MECHANISM=external"
            "PROWLARR__UPDATE__MECHANISM=external"
          ] ++ lib.optionals ssoPrototype [
            "MEDIA_STACK_SSO_PROTOTYPE=true"
            "MEDIA_STACK_PLUGIN_BUNDLES=${pinnedPluginManifest}"
          ];
          ExposedPorts = {
            "8099/tcp" = { }; "8096/tcp" = { }; "5055/tcp" = { };
            "8989/tcp" = { }; "7878/tcp" = { }; "9696/tcp" = { };
            "8080/tcp" = { };
          };
          # HAOS Supervisor owns /data and /media mounts. Declaring
          # /media/media-stack as an OCI VOLUME would let Docker create an
          # anonymous nested mount that masks the Supervisor media share.
          WorkingDir = "/";
        };
      };
      image = mkImage false;
      ssoPrototypeImage = mkImage true;
    in {
      packages.${system} = {
        default = image;
        mediaImage = image;
        inherit ssoPrototypeImage;
      };
    };
}
