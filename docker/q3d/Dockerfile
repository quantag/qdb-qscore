# q3d: transpiles QASM for an IBM Quantum backend and returns the layout for the 3D view
# (/transpile on cloud.quantag-it.com:444). Code: scripts/q3d (same as /home/admin/work/q3d
# on the old server, port 5036, python 3.10).
# Build context: the repository root.
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/q3d
WORKDIR /app
COPY scripts/q3d/reqs.txt .
RUN pip install --no-cache-dir -r reqs.txt gunicorn==23.0.0

# app.py serves the samples from ./qasm (/samples)
COPY scripts/q3d/app.py .
COPY scripts/q3d/qasm ./qasm

# IBM Quantum account: QiskitRuntimeService() reads ~/.qiskit/qiskit-ibm.json, mounted
# read-only by docker-compose.yml from the host (not in the image, not in git)
RUN useradd --system --uid 10004 --create-home --home-dir /home/q3d --shell /usr/sbin/nologin q3d
USER q3d

EXPOSE 5036
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5036/health', timeout=4)"
# gunicorn instead of app.run(), which listens on 127.0.0.1 only
CMD ["gunicorn", "--bind", "0.0.0.0:5036", "--workers", "2", "--threads", "4", "--timeout", "300", "app:app"]
