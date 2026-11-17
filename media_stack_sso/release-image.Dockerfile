# Only built after the entire experimental SSO Docker/WebKit smoke suite passes.
# Separate OCI package means it cannot silently replace the stable Media Stack.
FROM haos-media-stack:sso-ci
ARG BUILD_VERSION
LABEL io.hass.name="Media Stack — HA sign-in preview" \
      io.hass.type="app" \
      io.hass.arch="amd64" \
      io.hass.version="${BUILD_VERSION}" \
      org.opencontainers.image.source="https://github.com/fowl2-bot/ha-openai-tunnel"
