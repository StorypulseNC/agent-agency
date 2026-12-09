# Agent Agency dashboard for a cloud host (Railway, Render, Fly.io, a small VPS...).
# Build:  docker build -t agent-agency .
# Run:    docker run -p 8000:8000 --env-file .env -v agency-data:/app/data -v agency-runs:/app/runs agent-agency
FROM python:3.12-slim

# Node.js for rendering video ads with Remotion, plus Chromium's system libraries.
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm chromium \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY agency ./agency
RUN pip install --no-cache-dir .
COPY . .
RUN cd studio && npm install --no-audit --no-fund

ENV PYTHONUNBUFFERED=1 AGENCY_BROWSER=/usr/bin/chromium
EXPOSE 8000
# Set DASHBOARD_PASSWORD in your host's environment settings before going live.
CMD ["agency", "serve", "--host", "0.0.0.0", "--port", "8000"]
