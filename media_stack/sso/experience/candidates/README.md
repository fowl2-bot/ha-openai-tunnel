# JE v2 source hardening record

The reviewed 2.1 source patch `patch_je_server_only_v2.py` is now **identical** to
the active `../patch_je_server_only.py`, SHA256
`35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309`.
Rebuilt twice from upstream commit `321701aeb2f27eee5d9514a8ec8ce87b90074247`
with .NET SDK 10.0.404, Jellyfin target jf12, RestoreLockedMode=true,
maxcpucount:1, no shared compiler. Identical DLL SHA256
`2ebf8acd8a78bc0455f75500513729a01143ebd5b89a18e8405fec399ad1753f`.
The deterministic vendored ZIP is separately pinned in the runtime manifest.
The CLR metadata scanner excludes browser JS/HTML and retains server-required
JSON; full Jellyfin 12.4 load/Seerr and WebKit runtime acceptance remains required.

Reco+ `1.0.42.0` source patch remains pinned to upstream
`88570cfa9a2184be4328b2417e4056803849cb1b` and reviewed patch SHA256
`440423dc339a2e627884e0407f009562a5beac609284e1cfd2e429dac5e7910f`.
Compiled twice from the pinned source under the isolated DawnHA .NET 10.0.404
SDK, targeting Jellyfin 12.4.0 with single-worker MSBuild and exact patch SHA.
Both resulting assemblies were byte-identical. Reviewed native DLL SHA256s:

- `Jellyfin.Plugin.RecoPlus.dll`: `94e152bd38a18a88e874e0b1432b4add0ecebcd63bac80d50c38fe37a6e65ff8`
- `RecoPlus.Engine.dll`: `62cae7db8d3ffe3772af5524e6eb10d5a1070e2dc2829a82a5e8d8e15293d665`
- Review ZIP: `484b915057f2fd54252ade911ed8f329a92e20321223a79c172053670da0e7eb`

The deterministic two-DLL bundle, source provenance and non-portable lock with
`REBASE_REQUIRED_AFTER_SHA256_VERIFICATION` are staged only in
`plugins/candidates/`. Both compiled .NET assemblies pass independent CLR
metadata audits, while the .NET resource inspector separately confirms no
embedded JS/HTML resource. The real 2.6 installer passes offline SHA256,
install, tamper rejection, disable/reinstall, rollback and configuration
persistence tests. **Reco+ remains absent from the active Nix plugin manifest**
until disposable Jellyfin native API, Seerr integration, performance, and
first-start/restart checks pass. No official web-injecting Reco+ binary may
enter the runtime manifest.
