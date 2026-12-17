# AGENTS.md

## Native OpenSSL builds (Dev Shell)

The Dev Shell image ships `libssl-dev`, `pkg-config` and `build-essential`,
so native builds that need OpenSSL headers and link libraries (for example
Rust `openssl-sys` crates) work without host provisioning.

If a native build fails on `openssl-sys`, `-lssl` or `-lcrypto`, run the
preflight from a repository checkout before changing the crate or vendoring
OpenSSL:

```sh
dev_shell_mcp/preflight-openssl.sh
```

It prints `openssl <version>` and `PREFLIGHT_OK` on success, or exits with a
stable code and actionable guidance (`10` missing `pkg-config`, `11` missing
`cc`, `12` missing OpenSSL pkg-config metadata, `13` compile/link failure,
`14` probe failed to run). It never installs packages.

- Do not install packages into a running HAOS app or restart active workers.
- Cross-target builds resolve dependencies inside the target container, not
  on the build host.
- For builds outside Dev Shell, use the disposable jLap build container
  (`host:jlap-build`, rootless podman, scratch context).
- Full details and the jLap alternative: `dev_shell_mcp/DOCS.md`, section
  "Native OpenSSL build dependencies".
