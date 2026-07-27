FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ARENA_HOST=0.0.0.0 \
    ARENA_PORT=8787 \
    ARENA_DB_PATH=/var/lib/arena/arena.sqlite3

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 arena
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py games.py openapi.json ./
COPY arena/ ./arena/
COPY sdk/ ./sdk/
COPY static/ ./static/
COPY migrations/ ./migrations/

RUN mkdir -p /var/lib/arena && chown -R arena:arena /app /var/lib/arena
USER arena

EXPOSE 8787
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8787/healthz', timeout=2)"

CMD ["python", "app.py"]
