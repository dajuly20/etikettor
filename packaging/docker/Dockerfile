# Etikettor as a headless MCP server (streamable HTTP at http://HOST:8790/mcp). Build from the repository root:
#   docker build -f packaging/docker/Dockerfile -t etikettor-mcp .
# or with packaging/docker/compose.yaml. See packaging/docker/README.md.
FROM python:3.12-slim

# Qt (PyQt5 wheels) needs these libraries even offscreen; fonts for the text renderer; cups-client for printing
# through a CUPS server (the host's socket or a CUPS server on the network).
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libfontconfig1 libdbus-1-3 libxkbcommon0 \
        fonts-liberation fonts-dejavu-core cups-client \
    && rm -rf /var/lib/apt/lists/*

COPY . /src
RUN pip install --no-cache-dir "/src[mcp]" && rm -rf /src

# 1000:1000 so files in the mounted data folder belong to the usual first user; group lp (7) for /dev/usb/lp*
RUN groupadd -g 1000 etikettor && useradd -u 1000 -g 1000 -G lp -m -d /data etikettor
USER etikettor
ENV QT_QPA_PLATFORM=offscreen PYTHONUNBUFFERED=1 HOME=/data \
    ETIKETTOR_MCP_DIR=/data/labels ETIKETTOR_MCP_HTTP=0.0.0.0:8790 ETIKETTOR_MCP_ALLOW_PRINT=0
WORKDIR /data
EXPOSE 8790
CMD ["etikettor-mcp"]
