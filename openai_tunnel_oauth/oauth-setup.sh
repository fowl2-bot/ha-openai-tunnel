#!/bin/sh
# Sourced from /command/with-contenv. Validate origin before templating.
set -eu
: "${HA_OAUTH_ORIGIN:=http://dawnha.local}"
: "${HA_OAUTH_LOCAL_TLS_BRIDGE:=false}"
case "$HA_OAUTH_LOCAL_TLS_BRIDGE" in
    true|false) ;;
    *) echo "oauth_setup: HA_OAUTH_LOCAL_TLS_BRIDGE must be true or false" >&2; exit 1 ;;
esac
HA_OAUTH_ORIGIN="${HA_OAUTH_ORIGIN%/}"
case "$HA_OAUTH_ORIGIN" in
    http://*) HA_OAUTH_SCHEME=http; authority="${HA_OAUTH_ORIGIN#http://}" ;;
    https://*) HA_OAUTH_SCHEME=https; authority="${HA_OAUTH_ORIGIN#https://}" ;;
    *) echo "oauth_setup: HA_OAUTH_ORIGIN must be an http(s) origin" >&2; exit 1 ;;
esac
case "$authority" in
    ""|*[!a-zA-Z0-9.:-]*) echo "oauth_setup: invalid OAuth hostname/port" >&2; exit 1 ;;
esac
host="${authority%%:*}"
case "$host" in
    ""|.*|*..*|*.) echo "oauth_setup: invalid OAuth hostname" >&2; exit 1 ;;
esac
if ! printf '%s' "$host" | grep -Eq '^[a-zA-Z0-9][a-zA-Z0-9.-]*$'; then
    echo "oauth_setup: invalid OAuth hostname" >&2
    exit 1
fi
# IPv6 literals and URLs with paths, credentials or query strings are disallowed.
if [ "$authority" != "$host" ]; then
    port="${authority#*:}"
    case "$port" in ""|*[!0-9]*) echo "oauth_setup: invalid origin port" >&2; exit 1 ;; esac
    if [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
        echo "oauth_setup: origin port out of range" >&2
        exit 1
    fi
else
    if [ "$HA_OAUTH_SCHEME" = "http" ]; then port=80; else port=443; fi
fi

# The loopback TLS bridge is not a general HTTPS destination override.
# Preserve exactly the external HTTPS issuer, and never expand the trust scope.
if [ "$HA_OAUTH_LOCAL_TLS_BRIDGE" = "true" ]; then
    if [ "$HA_OAUTH_SCHEME" != "https" ] || [ "$port" -ne 443 ]; then
        echo "oauth_setup: local TLS bridge requires HTTPS on port 443" >&2
        exit 1
    fi
    case "$host" in
        *.ts.net) ;;
        *) echo "oauth_setup: local TLS bridge only supports .ts.net issuers" >&2; exit 1 ;;
    esac
fi

# HA's URL discovery matches the literal request Host and port.
# The proxy-to-Core leg is HTTP, so without an explicit :443 HA would
# incorrectly read the HTTPS issuer's Host as port 80 and return a 404.
# Keep custom origin ports unchanged.
upstream_authority="$authority"
if [ "$HA_OAUTH_SCHEME" = "https" ] && [ "$authority" = "$host" ]; then
    upstream_authority="$host:443"
fi

# MagicDNS is reachable from the HAOS app, but Docker's embedded resolver
# does not resolve tailnet hostnames. Pin only the configured HTTPS .ts.net
# issuer in this container. Never change Docker/HAOS DNS or disable TLS checks.
# Re-resolved on every app start; a changed tailnet address needs a restart.
if [ "$HA_OAUTH_SCHEME" = "https" ] && [ "$HA_OAUTH_LOCAL_TLS_BRIDGE" != "true" ]; then
    case "$host" in
        *.ts.net)
            magicdns_reply="$(timeout 5 nslookup "$host" 100.100.100.100 2>/dev/null || true)"
            tailnet_ip="$(printf '%s\n' "$magicdns_reply" | awk '
                /^Name:[[:space:]]/ { seen = 1; next }
                seen && /^Address:[[:space:]]/ {
                    ip = $2
                    count = split(ip, octet, ".")
                    valid = count == 4 && octet[1] == 100 && octet[2] >= 64 && octet[2] <= 127
                    if (valid) {
                        for (i = 1; i <= 4; i++) {
                            if (octet[i] !~ /^[0-9]+$/ || octet[i] < 0 || octet[i] > 255)
                                valid = 0
                        }
                    }
                    if (valid) { print ip; exit }
                }
            ')"
            if [ -n "$tailnet_ip" ]; then
                printf '%s %s\n' "$tailnet_ip" "$host" >> /etc/hosts
                printf 'oauth_dns hosts_override=enabled source=magicdns host=%s\n' "$host"
            else
                printf 'oauth_dns hosts_override=skipped reason=no_valid_tailnet_ipv4 host=%s\n' "$host"
            fi
            ;;
    esac
fi

if [ "$HA_OAUTH_SCHEME" = "http" ]; then
    listen_port="$port"
    # Container-only hostname override (does not affect browsers/HAOS).
    printf '127.0.0.1 %s\n' "$host" >> /etc/hosts
    MCP_SERVER_URL="$HA_OAUTH_ORIGIN/mcp"
    host_regex="$(printf '%s' "$host" | sed 's/[.]/[.]/g')"
    HARPOON_HOSTS_INCLUDE_REGEX="^$host_regex$"
    export HARPOON_HOSTS_INCLUDE_REGEX
else
    # For HTTPS, the local proxy handles MCP + discovery, while Harpoon
    # forwards token/revocation calls to the specifically approved HTTPS origin.
    # The loopback TLS bridge, when enabled, resolves only this origin privately.
    listen_port=8098
    MCP_SERVER_URL="http://127.0.0.1:8098/mcp"
    MCP_OAUTH_TRUSTED_ORIGINS="$HA_OAUTH_ORIGIN"
    HARPOON_OAUTH_FORWARD_ORIGINS="$HA_OAUTH_ORIGIN"
    export MCP_OAUTH_TRUSTED_ORIGINS HARPOON_OAUTH_FORWARD_ORIGINS
fi
export HA_OAUTH_ORIGIN HA_OAUTH_SCHEME HA_OAUTH_LOCAL_TLS_BRIDGE MCP_SERVER_URL HARPOON_ALLOW_PLAINTEXT_HTTP=true
sed -e "s|__HA_LISTEN_PORT__|$listen_port|g" \
    -e "s|__HA_OAUTH_HOST__|$host|g" \
    -e "s|__HA_OAUTH_AUTHORITY__|$upstream_authority|g" \
    /etc/nginx/http.d/default.conf.template > /etc/nginx/http.d/default.conf

# When Serve is interface-bound, HTTPS cannot hairpin from this Docker bridge.
# Keep the advertised HTTPS issuer unchanged, but resolve it to an isolated
# local TLS listener *inside this app only*. Generate a fresh, short-scoped
# private CA and matching leaf at startup. Delete the CA signing key before
# starting the client; the client trusts only the resulting CA certificate
# in addition to its normal system trust. Browser HTTPS still uses Serve.
if [ "$HA_OAUTH_LOCAL_TLS_BRIDGE" = "true" ]; then
    tls_dir=/run/oauth-loopback
    umask 077
    mkdir -p "$tls_dir"
    openssl req -x509 -new -nodes -newkey ec \
        -pkeyopt ec_paramgen_curve:prime256v1 \
        -keyout "$tls_dir/ca.key" -out "$tls_dir/ca.pem" \
        -days 367 -subj '/CN=OAuth tunnel app loopback CA' \
        -addext 'basicConstraints=critical,CA:TRUE' \
        -addext 'keyUsage=critical,keyCertSign,cRLSign' >/dev/null 2>&1
    openssl req -new -nodes -newkey ec \
        -pkeyopt ec_paramgen_curve:prime256v1 \
        -keyout "$tls_dir/server.key" -out "$tls_dir/server.csr" \
        -subj "/CN=$host" >/dev/null 2>&1
    printf 'subjectAltName=DNS:%s\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n' \
        "$host" > "$tls_dir/server.ext"
    openssl x509 -req -in "$tls_dir/server.csr" \
        -CA "$tls_dir/ca.pem" -CAkey "$tls_dir/ca.key" \
        -set_serial 1 -out "$tls_dir/server.pem" \
        -days 366 -sha256 -extfile "$tls_dir/server.ext" >/dev/null 2>&1
    rm -f "$tls_dir/ca.key" "$tls_dir/server.csr" "$tls_dir/server.ext"
    chmod 600 "$tls_dir/server.key"
    openssl verify -CAfile "$tls_dir/ca.pem" \
        -verify_hostname "$host" "$tls_dir/server.pem" >/dev/null
    sed -e "s|__HA_OAUTH_HOST__|$host|g" \
        -e "s|__HA_OAUTH_AUTHORITY__|$upstream_authority|g" \
        /etc/nginx/http.d/oauth-local-tls.conf.template \
        > /etc/nginx/http.d/oauth-local-tls.conf
    # No other app or tailnet node receives this hostname override or CA.
    printf '127.0.0.1 %s\n' "$host" >> /etc/hosts
    CA_BUNDLE="$tls_dir/ca.pem"
    export CA_BUNDLE
    printf 'oauth_tls bridge=enabled transport=container_loopback tls_verified=yes\n'
    printf 'oauth_dns hosts_override=loopback host=%s\n' "$host"
fi

printf 'oauth_setup: issuer=%s mcp=%s mode=%s\n' "$HA_OAUTH_ORIGIN" "$MCP_SERVER_URL" "$HA_OAUTH_SCHEME"
