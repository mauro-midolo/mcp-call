FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends asterisk curl ca-certificates python3 python3-venv \
 && rm -rf /var/lib/apt/lists/* \
 && rm -rf /etc/asterisk/*

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY app /app
WORKDIR /app
CMD ["/opt/venv/bin/python", "/app/main.py"]

# Etichette per Home Assistant e per collegare l'immagine al repository su GitHub.
# BUILD_ARCH e BUILD_VERSION li passano sia il Supervisor sia la CI.
ARG BUILD_ARCH=amd64
ARG BUILD_VERSION=dev
LABEL io.hass.type="addon" \
      io.hass.name="Telefonista AI" \
      io.hass.arch="${BUILD_ARCH}" \
      io.hass.version="${BUILD_VERSION}" \
      org.opencontainers.image.title="Telefonista AI" \
      org.opencontainers.image.description="Add-on di Home Assistant: telefonate con Gemini Live dalla linea del FRITZ!Box" \
      org.opencontainers.image.source="https://github.com/mauro-midolo/mcp-call" \
      org.opencontainers.image.version="${BUILD_VERSION}"
