{
  description = "Evaluate Nixflix config reconcilers without booting NixOS or systemd";

  inputs = {
    # Pinned upstream source. A generated flake.lock will also pin dependencies.
    nixflix.url = "github:kiriwalawren/nixflix/7e4439a2651e6dbfe401f137524764303fbdc76b";
    nixpkgs.url = "github:NixOS/nixpkgs/d5cc6833999746cffdfe0598f7bc801a57b887a9";
    nixflix.inputs.nixpkgs.follows = "nixpkgs";
  };

  outputs = { self, nixpkgs, nixflix }:
    let
      system = "x86_64-linux";
      lib = nixpkgs.lib;
      pkgs = nixpkgs.legacyPackages.${system};

      # We evaluate Nixflix's normal NixOS module to *extract* the shell
      # payloads of its oneshot configuration units. We neither build the
      # system closure nor boot systemd. The host remains untouched.
      evaluation = lib.nixosSystem {
        inherit system;
        modules = [
          nixflix.nixosModules.default
          ({ lib, ... }: {
            system.stateVersion = "25.11";
            boot.isContainer = true;
            nixpkgs.config.allowUnfree = true;

            nixflix.enable = true;
            nixflix.sonarr.enable = true;
            nixflix.radarr.enable = true;
            nixflix.prowlarr.enable = true;

            # References, not real secrets. The generated shell reads files
            # only at runtime; *never* put API key values in the Nix store.
            nixflix.sonarr.config.apiKey = {
              _secret = "/tmp/nixflix-poc-sonarr-key";
            };
            nixflix.radarr.config.apiKey = {
              _secret = "/tmp/nixflix-poc-radarr-key";
            };
            nixflix.prowlarr.config.apiKey = {
              _secret = "/tmp/nixflix-poc-prowlarr-key";
            };

            # The mock HTTP server exists only within GitHub Actions.
            nixflix.prowlarr.config.hostConfig.port = 19696;

            # Override generated defaults so the test updates one existing
            # mock Prowlarr application, not deletes unknown entries.
            nixflix.prowlarr.config.applications = [
              {
                name = "Sonarr";
                implementationName = "Sonarr";
                apiKey = { _secret = "/tmp/nixflix-poc-sonarr-key"; };
                baseUrl = "http://sonarr:8989";
                prowlarrUrl = "http://prowlarr:9696";
              }
            ];
          })
        ];
      };

      unitNames = [
        "sonarr-config"
        "sonarr-rootfolders"
        "radarr-config"
        "radarr-rootfolders"
        "prowlarr-config"
        "prowlarr-applications"
      ];

      scriptFor = name:
        let
          unit = evaluation.config.systemd.services.${name} or (throw "Nixflix did not produce ${name}");
        in
        unit.script or (throw "Nixflix unit ${name} has no script");

      # Copy exact Nixflix-generated scripts to an output that could be run
      # from an ordinary container with the Nix store closure and credentials.
      exports = pkgs.runCommand "nixflix-extracted-config-scripts" { } (
        ''
          mkdir -p "$out/bin"
        '' + lib.concatMapStringsSep "\n" (name:
          let
            script = pkgs.writeShellScript "nixflix-${name}" (scriptFor name);
          in
          ''
            cp ${script} "$out/bin/${name}"
            chmod 0555 "$out/bin/${name}"
          '') unitNames
      );
    in
    {
      packages.${system} = {
        default = exports;
        scripts = exports;
      };
    };
}
