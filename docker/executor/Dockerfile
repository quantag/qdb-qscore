# Python executor of QSCore for desktop sessions (scripts/qdb-decom/app.py, the same executor
# as in Coder workspaces): QSCore sends the wrapped Python program (Qiskit, Tket or CUDA-Q
# debug bridge), the executor saves it to a file and runs it with the python of /opt/venv
# (QDB_DECOM_DEFAULT_ENV), with a timeout. Packages: scripts/qdb-decom/reqs-desktop.txt, the
# versions of the Studio samples (qiskit 2.5.2, CUDA-Q 0.16).
#
# Not published and not behind Apache: only QSCore calls it, over the internal network
# "executor" of docker-compose.yml (no internet access). It runs user code: no secrets,
# read-only file system, limits in docker-compose.yml.
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib HOME=/tmp \
    QDB_DECOM_DEFAULT_ENV=/opt/venv QDB_DECOM_TIMEOUT=170
COPY scripts/qdb-decom/reqs-desktop.txt /opt/reqs-desktop.txt
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /opt/reqs-desktop.txt

COPY scripts/qdb-decom/app.py /app/app.py

# app.py writes logs/app.log and scripts/script<time>.py (every program) to the current
# folder: /app/work (volume). The volume "dap" is mounted read-only (the program files of
# the upload session); programs write circuit images and TKET HTML renders to the writable
# /var/dap/images/<session>.png|.html, which dapp serves to the extension. uid 10001 = dapp,
# the owner of that folder.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin executor \
 && mkdir -p /app/work/scripts /app/work/logs /var/dap/images && chown -R executor /app/work /var/dap
USER executor
WORKDIR /app/work

EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD /opt/venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=4)"
# logs/ and scripts/ are created again for a volume made before they existed in the image.
# QDB_DECOM_TIMEOUT (170 s) is below the 180 s QSCore waits; a program that runs longer is
# killed. --access-logfile -: every POST /dec in "docker compose logs executor".
CMD ["sh", "-c", "mkdir -p logs scripts && exec /opt/venv/bin/gunicorn --pythonpath /app --access-logfile - --bind 0.0.0.0:5000 --workers 2 --threads 4 --timeout 300 app:app"]
