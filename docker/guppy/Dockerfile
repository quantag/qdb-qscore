# Guppy: compiles Guppy (guppylang) functions to HUGR (/guppy on cloud.quantag-it.com:444).
# Code: scripts/guppy (same as /home/qbit/guppy on the old server, port 5038).
# Runs user code (exec in compile_worker.py): no secrets or shared volumes in this container.
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY scripts/guppy/reqs.txt .
RUN pip install --no-cache-dir -r reqs.txt gunicorn==23.0.0

COPY scripts/guppy/app.py scripts/guppy/compile_worker.py ./

# app.py writes ./logs (service.log and every uploaded source, volume)
RUN useradd --system --uid 10005 --no-create-home --shell /usr/sbin/nologin guppy \
 && mkdir -p /app/logs && chown guppy /app/logs
USER guppy

EXPOSE 5038
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5038/health', timeout=4)"
# gunicorn instead of app.run(), which listens on 127.0.0.1 only
CMD ["gunicorn", "--bind", "0.0.0.0:5038", "--workers", "1", "--threads", "4", "--timeout", "120", "app:app"]
