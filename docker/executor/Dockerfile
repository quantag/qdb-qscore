# Python executor of QSCore (qdb-decom server2.py): runs the wrapped Python (Qiskit) program
# of a debug session and returns the result. Code: scripts/qdb-decom/server2.py (same as
# /home/qbit/qdb-decom on the old server, port 5000). Packages: reqs-server2.txt (pip freeze
# of its venv on the old server; reqs.txt is for app.py, the executor of Coder workspaces).
#
# Not published and not behind Apache: only QSCore calls it, over the internal network
# "executor" of docker-compose.yml (no internet access). It runs user code (exec): no
# secrets, read-only file system, limits in docker-compose.yml.
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
COPY scripts/qdb-decom/reqs-server2.txt .
RUN pip install --no-cache-dir -r reqs-server2.txt gunicorn==23.0.0

COPY scripts/qdb-decom/server2.py .

# server2.py writes app.log and scripts/script<time>.py to the current folder: /app/work (volume).
# Programs write circuit images and TKET HTML renders to /var/dap/images/<session>.png|.html
# (only this subfolder of the volume "dap" is mounted), which dapp serves to the extension.
# uid 10001 = dapp, the owner of that folder.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin executor \
 && mkdir -p /app/work/scripts /var/dap/images && chown -R executor /app/work /var/dap
USER executor
WORKDIR /app/work

EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=4)"
# --access-logfile -: every POST /dec in "docker compose logs executor"
CMD ["gunicorn", "--pythonpath", "/app", "--access-logfile", "-", "--bind", "0.0.0.0:5000", "--workers", "2", "--threads", "4", "--timeout", "300", "server2:app"]
