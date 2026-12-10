# Match the official tunnel binary already used in this HAOS app repository.
FROM ghcr.io/openai/tunnel-client:v0.0.21 AS tunnel

FROM debian:trixie-slim
ARG BUILD_VERSION=0.1.0
ARG BUILD_ARCH=amd64
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}"

ENV DEBIAN_FRONTEND=noninteractive \
    PATH=/opt/devshell/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
ENV T3CODE_ENVIRONMENT_LABEL=DawnHA

# Base OS/runtime tools only. Do not install python/python3/pip packages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       bash \
       build-essential \
       ca-certificates \
       cron \
       curl \
       dnsutils \
       fd-find \
       file \
       git \
       gosu \
       iproute2 \
       jq \
       lsof \
       libssl-dev \
       openssh-client \
       patch \
       pkg-config \
       procps \
       ripgrep \
       rsync \
       sqlite3 \
       tini \
       tmux \
       unzip \
       xz-utils \
       zip \
       zstd \
    && rm -rf /var/lib/apt/lists/* \
    && if command -v fdfind >/dev/null && ! command -v fd >/dev/null; then ln -s /usr/bin/fdfind /usr/local/bin/fd; fi

# Native OpenSSL build dependencies must be discoverable via pkg-config and
# usable by cc at link time. Checked here so the assertion also covers
# cross-target (aarch64) builds, which run no post-build smoke test.
RUN set -eu; \
    pkg-config --exists openssl; \
    printf 'openssl %s\n' "$(pkg-config --modversion openssl)"; \
    printf '#include <openssl/ssl.h>\nint main(void) { return (int) (OpenSSL_version_num() == 0); }\n' \
      | cc -x c - $(pkg-config --cflags --libs openssl) -o /tmp/devshell-openssl-smoke; \
    /tmp/devshell-openssl-smoke; \
    rm -f /tmp/devshell-openssl-smoke

# Pinned GitHub CLI release, checksum-verified.
ARG GH_VERSION=2.106.0
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) checksum=a476449fa9625413c54a3734eded62e9e480e49f421ff08e7f3b3879c059a033 ;; \
        arm64) checksum=5e8a0c51e1a8345f36bd0b8bb88604b6a5388df16f3ab3e3b9b6d794fa223a67 ;; \
        *) echo "Unsupported GitHub CLI architecture: $arch" >&2; exit 1 ;; \
    esac; \
    asset="gh_${GH_VERSION}_linux_${arch}.tar.gz"; \
    curl --fail --location --silent --show-error --retry 3 \
      "https://github.com/cli/cli/releases/download/v${GH_VERSION}/${asset}" -o "/tmp/${asset}"; \
    printf '%s  %s\n' "$checksum" "/tmp/${asset}" | sha256sum --check --status; \
    tar -xzf "/tmp/${asset}" -C /usr/local/bin --strip-components=2 "gh_${GH_VERSION}_linux_${arch}/bin/gh"; \
    chmod 0755 /usr/local/bin/gh; \
    rm "/tmp/${asset}"; \
    gh --version

# Pinned uv/uvx, checksum-verified. Keep them in the immutable image.
ARG UV_VERSION=0.13.13
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) uv_target=x86_64-unknown-linux-gnu; checksum=f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9 ;; \
        arm64) uv_target=aarch64-unknown-linux-gnu; checksum=0fde2c32458c8679c6abfd391a99a3c313527d777859ac2331aa9882bff0aa9e ;; \
        *) echo "Unsupported uv architecture: $arch" >&2; exit 1 ;; \
    esac; \
    asset="uv-${uv_target}.tar.gz"; \
    curl --fail --location --silent --show-error --retry 3 \
      "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/${asset}" -o "/tmp/${asset}"; \
    printf '%s  %s\n' "$checksum" "/tmp/${asset}" | sha256sum --check --status; \
    mkdir -p /opt/devshell/bin /opt/devshell/python; \
    tar -xzf "/tmp/${asset}" -C /tmp "uv-${uv_target}/uv" "uv-${uv_target}/uvx"; \
    install -m 0755 "/tmp/uv-${uv_target}/uv" /opt/devshell/bin/uv; \
    install -m 0755 "/tmp/uv-${uv_target}/uvx" /opt/devshell/bin/uvx; \
    rm -rf "/tmp/${asset}" "/tmp/uv-${uv_target}"; \
    /opt/devshell/bin/uv --version; \
    /opt/devshell/bin/uvx --version

# Immutable managed Python runtime and locked image runtime dependencies.
ARG DEVSHELL_PYTHON_VERSION=3.14.10
COPY requirements-runtime.txt /tmp/requirements-runtime.txt
RUN set -eu; \
    export UV_PYTHON_INSTALL_DIR=/opt/devshell/python; \
    export UV_PYTHON_PREFERENCE=only-managed; \
    export UV_NO_CACHE=1; \
    uv python install --install-dir /opt/devshell/python "${DEVSHELL_PYTHON_VERSION}"; \
    uv venv --python "${DEVSHELL_PYTHON_VERSION}" --no-project /opt/devshell/venv; \
    uv pip install --python /opt/devshell/venv/bin/python --no-cache -r /tmp/requirements-runtime.txt; \
    /opt/devshell/venv/bin/python -c 'import relay_shell, waitress, uvicorn, ssl; print(ssl.OPENSSL_VERSION); assert ssl.OPENSSL_VERSION.startswith("OpenSSL 3.5.10 "); print("runtime deps ok")'; \
    /opt/devshell/venv/bin/relay-shell --help >/dev/null; \
    ln -sf /opt/devshell/venv/bin/relay-shell /opt/devshell/bin/relay-shell; \
    if [ -x /opt/devshell/venv/bin/waitress-serve ]; then ln -sf /opt/devshell/venv/bin/waitress-serve /opt/devshell/bin/waitress-serve; fi; \
    printf 'export PATH=/opt/devshell/bin:$PATH\n' > /etc/profile.d/99-devshell.sh; \
    rm -f /tmp/requirements-runtime.txt

COPY --from=tunnel /usr/bin/tunnel-client /usr/local/bin/tunnel-client
RUN groupadd --gid 10001 devshell \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /data/home --shell /bin/bash devshell \
    && groupadd --gid 10002 tunnel \
    && useradd --uid 10002 --gid 10002 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin tunnel \
    && groupadd --gid 10003 orch-mcp \
    && usermod --append --groups orch-mcp devshell \
    && useradd --uid 10003 --gid 10002 --groups orch-mcp --no-create-home --home-dir /data/orch-tunnel-home --shell /usr/sbin/nologin orch-tunnel \
    && mkdir -p /data \
    && chmod 0755 /usr/local/bin/tunnel-client

COPY ha-lock /usr/local/bin/ha-lock
COPY cron-job-run /usr/local/bin/cron-job-run
COPY orch_web_runtime.py /usr/local/bin/orch_web_runtime.py
COPY orch_watch_runtime.py /usr/local/bin/orch_watch_runtime.py
COPY start.py /usr/local/bin/dev-shell-start.py
RUN chmod 0755 /usr/local/bin/ha-lock \
    && chmod 0755 /usr/local/bin/cron-job-run \
    && chmod 0644 /usr/local/bin/orch_web_runtime.py /usr/local/bin/orch_watch_runtime.py /usr/local/bin/dev-shell-start.py

# Leave working directory independent of the initially empty /data volume.
WORKDIR /
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/devshell/venv/bin/python", "/usr/local/bin/dev-shell-start.py"]
