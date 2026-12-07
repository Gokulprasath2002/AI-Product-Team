# The web app in a container. Agent tests still run in their own sandbox containers,
# started through the host's Docker (the socket is mounted in docker-compose.yml).
FROM python:3.12-slim

# Docker CLI only (no daemon), to start the test sandbox on the host's Docker.
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker

# Optional: behind a TLS-inspecting proxy (Zscaler etc.), put its root certificate
# next to this file as extra-ca.crt before building. The glob makes it optional.
COPY requirements.txt extra-ca.cr[t] /tmp/
RUN if [ -f /tmp/extra-ca.crt ]; then cp /tmp/extra-ca.crt /usr/local/share/ca-certificates/extra-ca.crt \
      && update-ca-certificates; fi
ENV REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    PIP_CERT=/etc/ssl/certs/ca-certificates.crt

RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /app
COPY . .

# Projects, memory.sqlite and logs live on a volume, so they survive a rebuild.
ENV AI_TEAM_DATA=/data HOST=0.0.0.0 PORT=8000 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
CMD ["python", "server.py"]
