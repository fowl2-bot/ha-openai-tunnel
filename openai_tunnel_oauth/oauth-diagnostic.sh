#!/bin/sh
# Read-only OAuth metadata validation through the local Nginx proxy.
# No user tokens or credentials are sent or logged.
if [ "${HA_OAUTH_SCHEME:-http}" = "http" ]; then
    url_base="${HA_OAUTH_ORIGIN}"
else
    url_base="http://127.0.0.1:8098"
fi
for name in oauth-authorization-server oauth-protected-resource; do
    url="$url_base/.well-known/$name"
    if body="$(wget -q -T 5 -O - "$url" 2>/dev/null)"; then
        case "$name" in
            oauth-authorization-server) required='"authorization_endpoint"' ;;
            oauth-protected-resource) required='"authorization_servers"' ;;
        esac
        if printf '%s' "$body" | grep -Fq "$required" &&
           printf '%s' "$body" | grep -Fq "$HA_OAUTH_ORIGIN"; then
            printf 'oauth_probe %s valid for configured origin %s\n' "$name" "$HA_OAUTH_ORIGIN"
        else
            printf 'oauth_probe %s invalid metadata for configured origin %s\n' "$name" "$HA_OAUTH_ORIGIN"
        fi
    else
        printf 'oauth_probe %s failed for configured origin %s\n' "$name" "$HA_OAUTH_ORIGIN"
    fi
done
# DNS diagnostic only: test Docker's configured resolver and Tailscale MagicDNS
# independently. Do not change /etc/resolv.conf, routing, or app credentials.
if [ "${HA_OAUTH_SCHEME:-http}" = "https" ]; then
    dns_host="${HA_OAUTH_ORIGIN#https://}"
    dns_host="${dns_host%%:*}"
    if ! command -v nslookup >/dev/null 2>&1 || ! command -v timeout >/dev/null 2>&1; then
        printf 'oauth_dns diagnostic_unavailable (nslookup or timeout missing)\n'
    else
        if timeout 5 nslookup "$dns_host" >/dev/null 2>&1; then
            printf 'oauth_dns default_resolver=ok host=%s\n' "$dns_host"
        else
            printf 'oauth_dns default_resolver=failed host=%s\n' "$dns_host"
        fi
        if timeout 5 nslookup "$dns_host" 100.100.100.100 >/dev/null 2>&1; then
            printf 'oauth_dns magicdns_resolver=ok host=%s dns=100.100.100.100\n' "$dns_host"
        else
            printf 'oauth_dns magicdns_resolver=failed host=%s dns=100.100.100.100\n' "$dns_host"
        fi
    fi
fi

# Check external HTTPS reachability with normal certificate validation.
# This sends no credentials; failures may be routing, TLS, or HTTP problems.
if [ "${HA_OAUTH_SCHEME:-http}" = "https" ]; then
    if wget -q -T 5 -O /dev/null "$HA_OAUTH_ORIGIN/.well-known/oauth-authorization-server" 2>/dev/null; then
        printf 'oauth_https auth_server_reachable=ok host=%s\n' "${HA_OAUTH_ORIGIN#https://}"
    else
        printf 'oauth_https auth_server_reachable=failed host=%s\n' "${HA_OAUTH_ORIGIN#https://}"
    fi
fi

exit 0
