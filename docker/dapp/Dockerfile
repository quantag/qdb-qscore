# dapp: receives the program files from the VS Code extension (/api2/public/submitFiles)
# and stores them in /var/dap/<session> for QSCore; serves circuit images and files.
# Build context: the repository root.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# app.py creates MAIN_FOLDER and IMAGE_FOLDER at import, before it reads dap-files.properties
# (defaults ./data and ./images in /app, which the unprivileged user cannot write)
ENV MAIN_FOLDER=/var/dap IMAGE_FOLDER=/var/dap/images
WORKDIR /app
COPY docker/dapp/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scripts/dapp/app.py .
COPY docker/dapp/dap-files.properties .

# Owner of the shared volume "dap": Docker copies this ownership into the empty volume
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin dapp \
 && mkdir -p /var/dap/images /app/logs \
 && chown -R dapp /var/dap /app/logs
USER dapp

EXPOSE 8150
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8150/health', timeout=4)"
CMD ["python", "app.py"]
