# gauth: Google login helper of the VS Code extension (/auth on cloud.quantag-it.com:444).
# Code: scripts/gauth (same as /home/qbit/gauth on the old server, port 5020).
# client_secret.json (Google OAuth client) is mounted read-only by docker-compose.yml, not in
# the image or in git. GAUTH_REDIRECT_URI must be an Authorized redirect URI of that client.
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY scripts/gauth/reqs.txt .
RUN pip install --no-cache-dir -r reqs.txt gunicorn==23.0.0

COPY scripts/gauth/gauth.py .

RUN useradd --system --uid 10008 --no-create-home --shell /usr/sbin/nologin gauth
USER gauth

EXPOSE 5020
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5020/health', timeout=4)"
# One process: issued tokens and the Flask session key live in the memory of the process
# (a login in progress is lost on restart)
CMD ["gunicorn", "--bind", "0.0.0.0:5020", "--workers", "1", "--threads", "8", "--timeout", "60", "gauth:app"]
