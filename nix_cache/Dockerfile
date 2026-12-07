FROM docker.io/library/debian:trixie-slim@sha256:ab3b3c8c5159eebfca4376430132d53c4d425f869c765ecbe47177a030da575d
RUN apt-get update && apt-get install -y --no-install-recommends nix-bin openssh-server python3 ca-certificates util-linux && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10578 nixcache \
    && useradd --uid 10578 --gid 10578 --home-dir /var/lib/nixcache --shell /bin/sh nixcache \
    && passwd -d nixcache \
    && install -d -m 0755 /var/lib/nixcache /run/sshd /etc/nix \
    && printf '%s\n' 'experimental-features = nix-command flakes' 'build-users-group =' 'max-jobs = 0' 'builders =' 'substituters =' 'sandbox = true' 'require-sigs = true' > /etc/nix/nix.conf
COPY entrypoint.py /usr/local/bin/cache-entrypoint
COPY serve.sh /usr/local/bin/cache-serve
RUN chmod 0755 /usr/local/bin/cache-entrypoint /usr/local/bin/cache-serve
EXPOSE 2222
ENTRYPOINT ["/usr/local/bin/cache-entrypoint"]
