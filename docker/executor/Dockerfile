# Python executor of QSCore for desktop sessions, and the builder of C programs with QNative circuits (scripts/qdb-decom/app.py, the same executor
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

# QNative (C programs with QNative circuits, POST /qnative, and gdbserver for QSCore's gdb server,
# POST /gdbserver): the Linux release from
# github.com/quantag/qnative-releases in /opt/qnative, gcc to build the program and gdb to run it
# (qarm-debug --qasm needs QNative 1.20 or newer). QNATIVE_VERSION: a tag (v1.20.0) or "latest".
ARG QNATIVE_VERSION=latest
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev gdb gdbserver curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && case "$(uname -m)" in aarch64|arm64) arch=aarch64 ;; *) arch=x86_64 ;; esac \
 && if [ "$QNATIVE_VERSION" = latest ]; then \
      url=https://github.com/quantag/qnative-releases/releases/latest/download/qarm-linux-$arch.tar.gz; \
    else \
      url=https://github.com/quantag/qnative-releases/releases/download/$QNATIVE_VERSION/qarm-$QNATIVE_VERSION-linux-$arch.tar.gz; \
    fi \
 && mkdir -p /opt/qnative && curl -fsSL --retry 3 "$url" | tar xz -C /opt/qnative --strip-components=1 \
 && ln -s /opt/qnative/bin/qarm-cc /opt/qnative/bin/qarm-debug /opt/qnative/bin/qarm-run /usr/local/bin/ \
 && (qarm-debug --help | grep -q -- --qasm \
     || echo "WARNING: QNative $QNATIVE_VERSION has no qarm-debug --qasm (1.20 or newer): C programs will not debug")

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
