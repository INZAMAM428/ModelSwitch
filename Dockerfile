FROM node:24-bookworm-slim AS web
WORKDIR /src/web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /src
RUN apt-get update && apt-get install -y --no-install-recommends curl libgomp1 libstdc++6 ca-certificates && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL --retry 3 https://github.com/ggml-org/llama.cpp/releases/download/b13813/llama-b13813-bin-ubuntu-x64.tar.gz -o /tmp/server.tar.gz \
    && echo '7bd102073c70aeab1e6e41907ce7a1399815dc4d68c764978d57fb8c763cc584  /tmp/server.tar.gz' | sha256sum -c - \
    && mkdir /opt/llama && tar -xzf /tmp/server.tar.gz -C /opt/llama --strip-components=1 && rm /tmp/server.tar.gz
COPY modelswitch ./modelswitch
COPY LICENSE NOTICE README.md pyproject.toml ./
COPY tools/ui.py tools/ui.py
RUN --mount=type=bind,from=web,source=/src/web,target=/src/web python tools/ui.py && pip install --no-cache-dir '.[worker]' \
    && useradd -u 10001 --create-home runner && mkdir /weights && chown runner /weights
ENV LLAMA_SERVER=/opt/llama/llama-server MODELSWITCH_WEIGHTS=/weights PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER runner
WORKDIR /home/runner
CMD ["uvicorn","modelswitch.api:create_app","--factory","--host","0.0.0.0","--port","8123"]
