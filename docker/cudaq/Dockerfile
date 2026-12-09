# CUDA-Q: runs CUDA-Q Python kernels on the CPU simulator (/cudaq on cloud.quantag-it.com:444).
# Code: scripts/cudaq-srv (= /home/admin/work/cudaqs on the old server, port 5040).
# Runs user code: no secrets or shared volumes in this container.
# Build context: the repository root.
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CUDAQ_TARGET=qpp-cpu
WORKDIR /app
COPY scripts/cudaq-srv/reqs.txt .
RUN pip install --no-cache-dir -r reqs.txt gunicorn==23.0.0

COPY scripts/cudaq-srv/app.py .

RUN useradd --system --uid 10006 --no-create-home --shell /usr/sbin/nologin cudaq
USER cudaq

EXPOSE 5040
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5040/health', timeout=4)"
# One process: cudaq.set_target() is global per process
CMD ["gunicorn", "--bind", "0.0.0.0:5040", "--workers", "1", "--threads", "4", "--timeout", "300", "app:app"]
