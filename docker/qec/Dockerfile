# QEC transform: encodes a QASM circuit with a QEC code using cudaq-qec (/qec on
# cloud.quantag-it.com:444). Code: scripts/qec_transform (same as qec-transform on the old
# server, port 5042).
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY scripts/qec_transform/reqs.txt .
RUN pip install --no-cache-dir -r reqs.txt gunicorn==23.0.0

COPY scripts/qec_transform/app.py .

# app.py creates ./logs at start
RUN useradd --system --uid 10007 --no-create-home --shell /usr/sbin/nologin qec \
 && mkdir -p /app/logs && chown qec /app/logs
USER qec

EXPOSE 5042
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import socket; socket.create_connection(('127.0.0.1', 5042), 4)"
CMD ["gunicorn", "--bind", "0.0.0.0:5042", "--workers", "1", "--threads", "4", "--timeout", "300", "app:app"]
