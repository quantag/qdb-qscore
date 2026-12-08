# PyZX: ZX-calculus optimize and render of QASM circuits (/pyzx on cloud.quantag-it.com:444).
# Code: scripts/pyzx (same as /home/qbit/pyzx on the old server, port 5037).
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
COPY scripts/pyzx/reqs.txt .
RUN pip install --no-cache-dir -r reqs.txt gunicorn==23.0.0

COPY scripts/pyzx/app.py .

# app.py writes to ./logs (app.log and every input/optimized QASM) and ./qasm_in (volumes)
RUN useradd --system --uid 10003 --no-create-home --shell /usr/sbin/nologin pyzx \
 && mkdir -p /app/logs /app/qasm_in \
 && chown pyzx /app/logs /app/qasm_in
USER pyzx

EXPOSE 5037
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5037/health', timeout=4)"
# gunicorn instead of app.run(): app.run() listens on 127.0.0.1 only (unreachable from outside
# the container). One process like on the old server (app.log is not shared between processes).
CMD ["gunicorn", "--bind", "0.0.0.0:5037", "--workers", "1", "--threads", "4", "--timeout", "300", "app:app"]
