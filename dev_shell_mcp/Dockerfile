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
       bash ca-certificates curl gh git gosu jq openssh-client tini \
    && rm -rf /var/lib/apt/lists/*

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

COPY start.py /usr/local/bin/dev-shell-start.py
 # Leave working directory independent of the initially empty /data volume.
WORKDIR /
ENTRYPOINT ["/usr/bin/tini", "--", "python", "/usr/local/bin/dev-shell-start.py"]
