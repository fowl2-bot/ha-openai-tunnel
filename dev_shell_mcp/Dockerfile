# Match the official tunnel binary already used in this HAOS app repository.
FROM ghcr.io/openai/tunnel-client:v0.0.21 AS tunnel

FROM python:3.12-slim-bookworm
ARG BUILD_VERSION=0.1.0
ARG BUILD_ARCH=amd64
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       bash build-essential ca-certificates curl git gosu jq openssh-client patch pkg-config tini tmux \
    && rm -rf /var/lib/apt/lists/*

# Use GitHub's pinned official CLI release instead of Debian Bookworm's gh 2.23.0.
# SHA-256 values are from gh_2.104.0_checksums.txt (cli/cli GitHub release).
ARG GH_VERSION=2.104.0
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) checksum=98cb101ad87dbbd3f6b2f2bfcbd43197ccd07643140121d8a9cfaa91eadbc24e ;; \
        arm64) checksum=cb34cefc6f4e77b90731374a2b737516bb8f3033c6ca46aa949e5344f68069e3 ;; \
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

# Pin relay-shell to the verified 0.5.3 release commit, not a floating branch.
RUN python -m pip install --no-cache-dir \
      'relay-shell @ git+https://github.com/rmednitzer/relay-shell.git@5657aeda770c87d9d77f7158658dbbd72bd768eb' \
    && relay-shell --help >/dev/null

COPY --from=tunnel /usr/bin/tunnel-client /usr/local/bin/tunnel-client
RUN groupadd --gid 10001 devshell \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /data/home --shell /bin/bash devshell \
    && groupadd --gid 10002 tunnel \
    && useradd --uid 10002 --gid 10002 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin tunnel \
    && mkdir -p /data \
    && chmod 0755 /usr/local/bin/tunnel-client

COPY ha-lock /usr/local/bin/ha-lock
RUN python -m pip install --no-cache-dir waitress==3.0.2
COPY orch_web_runtime.py /usr/local/bin/orch_web_runtime.py
COPY start.py /usr/local/bin/dev-shell-start.py
 # Leave working directory independent of the initially empty /data volume.
WORKDIR /
ENTRYPOINT ["/usr/bin/tini", "--", "python", "/usr/local/bin/dev-shell-start.py"]
