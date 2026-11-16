# Add mandatory Supervisor metadata to the tested Nix-built OCI image.
FROM haos-media-stack:ci
ARG BUILD_VERSION
LABEL io.hass.name="Media Stack" \
      io.hass.type="app" \
      io.hass.arch="amd64" \
      io.hass.version="${BUILD_VERSION}" \
      org.opencontainers.image.source="https://github.com/fowl2-bot/ha-openai-tunnel"
