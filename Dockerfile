FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    YOUTUBE_MCP_HOME=/data/.youtube-mcp

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 10001 ytmcp
WORKDIR /app

COPY pyproject.toml README.md MANIFEST.in ./
COPY src ./src

RUN pip install --no-cache-dir . \
    && mkdir -p /data/.youtube-mcp \
    && chown -R ytmcp:ytmcp /data /app

USER ytmcp
VOLUME ["/data/.youtube-mcp"]

ENTRYPOINT ["yt-mcp"]
CMD ["serve", "--transport", "stdio"]
