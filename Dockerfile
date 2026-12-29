FROM node:22-bookworm-slim
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 \
    HYPERFRAMES_BROWSER_PATH=/usr/bin/chromium HYPERFRAMES_NO_TELEMETRY=1 \
    SARVAM_PAPERS_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-venv ffmpeg chromium fonts-noto-core espeak-ng ca-certificates \
    && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/venv \
    && mkdir /data && chown node:node /data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/package*.json ./backend/
RUN cd backend && npm ci --no-audit --no-fund
COPY backend/*.py ./backend/
COPY backend/scene-skill/ ./backend/scene-skill/
COPY local_ui/index.html ./local_ui/
COPY fonts/anek-latin.woff2 fonts/OFL.txt ./fonts/
COPY tests/*.py ./tests/
USER node
RUN python -m unittest -q
EXPOSE 8077
CMD ["python", "-m", "uvicorn", "backend.api:app", "--host", "0.0.0.0", "--port", "8077"]
