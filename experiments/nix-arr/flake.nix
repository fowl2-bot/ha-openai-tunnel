{
  description = "Experimental systemd-free, Nix-built combined Servarr image for HAOS";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      inherit (pkgs) lib;

      # A small service supervisor, not full NixOS activation/systemd.
      service = name: exe: pkgs.writeShellScriptBin "haos-run-${name}" ''
        set -eu
        export HOME=/data/${name}
        export XDG_CONFIG_HOME=/data/${name}
        export DOTNET_CLI_HOME=/data/${name}
        exec ${pkgs.runit}/bin/chpst -u ${name}:media ${exe} \
          -nobrowser -data=/data/${name}
      '';

      sonarrRun = service "sonarr" (lib.getExe pkgs.sonarr);
      radarrRun = service "radarr" "${pkgs.radarr}/bin/Radarr";
      prowlarrRun = service "prowlarr" (lib.getExe pkgs.prowlarr);

      launcher = pkgs.writeShellScriptBin "haos-nix-arr-start" ''
        set -eu
        umask 0002

        # /data will be a Supervisor-managed persistent directory. Do not
        # recursively change ownership of an existing media installation.
        ${pkgs.coreutils}/bin/install -d -o sonarr   -g media -m 2770 /data/sonarr
        ${pkgs.coreutils}/bin/install -d -o radarr   -g media -m 2770 /data/radarr
        ${pkgs.coreutils}/bin/install -d -o prowlarr -g media -m 2770 /data/prowlarr

        ${pkgs.runit}/bin/runsvdir /etc/service &
        supervisor=$!

        stop() {
          trap - TERM INT
          for svc in sonarr radarr prowlarr; do
            ${pkgs.runit}/bin/sv -w 12 down "/etc/service/$svc" || true
          done
          kill "$supervisor" 2>/dev/null || true
          wait "$supervisor" || true
        }

        trap 'stop; exit 0' TERM INT
        wait "$supervisor"
      '';

      image = pkgs.dockerTools.buildLayeredImage {
        name = "haos-nix-arr-probe";
        tag = "ci";

        contents = [
          pkgs.sonarr pkgs.radarr pkgs.prowlarr
          pkgs.runit pkgs.tini pkgs.coreutils
          pkgs.bash pkgs.cacert pkgs.tzdata
          pkgs.dockerTools.binSh
          sonarrRun radarrRun prowlarrRun launcher
        ];

        extraCommands = ''
          mkdir -p etc/service/sonarr etc/service/radarr etc/service/prowlarr
          mkdir -p data tmp run media var/empty
          chmod 1777 tmp
          ln -s ${sonarrRun}/bin/haos-run-sonarr etc/service/sonarr/run
          ln -s ${radarrRun}/bin/haos-run-radarr etc/service/radarr/run
          ln -s ${prowlarrRun}/bin/haos-run-prowlarr etc/service/prowlarr/run

          cat > etc/passwd <<'EOF'
          root:x:0:0:root:/root:/bin/sh
          sonarr:x:2101:2100:Sonarr:/data/sonarr:/bin/sh
          radarr:x:2102:2100:Radarr:/data/radarr:/bin/sh
          prowlarr:x:2103:2100:Prowlarr:/data/prowlarr:/bin/sh
          EOF
          cat > etc/group <<'EOF'
          root:x:0:
          media:x:2100:sonarr,radarr,prowlarr
          EOF
        '';

        config = {
          Entrypoint = [ "${pkgs.tini}/bin/tini" "--" "${launcher}/bin/haos-nix-arr-start" ];
          Env = [
            "TZ=UTC"
            "PATH=${lib.makeBinPath [ pkgs.coreutils pkgs.runit pkgs.bash ]}"
            "TZDIR=${pkgs.tzdata}/share/zoneinfo"
            "LANG=C.UTF-8"
            "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
            "SONARR__UPDATE__MECHANISM=external"
            "RADARR__UPDATE__MECHANISM=external"
            "PROWLARR__UPDATE__MECHANISM=external"
          ];
          ExposedPorts = {
            "8989/tcp" = { };
            "7878/tcp" = { };
            "9696/tcp" = { };
          };
          Volumes = { "/data" = { }; };
          WorkingDir = "/";
        };
      };
    in {
      packages.${system} = {
        default = image;
        arrImage = image;
      };
    };
}
