# Debugger backend in Docker

QSCore and dapp (the upload service) of the VS Code extension in Docker on
cloud.quantag-it.com (116.203.230.46). Apache of that server is the reverse proxy and
TLS, as on the old server (cryspprod3, 78.47.44.63).

| Container | What | Public address |
| --- | --- | --- |
| `qscore` | QSCore, DAP server (`docker/qscore/Dockerfile`, built from this repository) | `node3.quantag-it.com:5555` (DAP), `:5556` (WebSocket) |
| `dapp` | upload service (`scripts/dapp/app.py`), writes `/var/dap/<session>`; listens on 127.0.0.1:8150 only | `https://cryspprod3.quantag-it.com:444/api2/...` via Apache |

`apache/quantag-debugger.conf` (installed into Apache of the host):

- `cryspprod3.quantag-it.com:444`: `/api2` to dapp, `/qs` to the QSCore WebSocket;
  everything else (`/api3` executor, `/api10`, `/api15`-`/api19`, `/api22`, ...) to the
  old server unchanged;
- `node3.quantag-it.com:443`: to the old server (its static site);
- port 80 for both names: certbot webroot, otherwise a redirect to https.

The names stay the same (the extension and users' `config.json` use them); only their
DNS records move. Volumes: `dap` (upload sessions, dapp writes and QSCore reads),
`qscore-logs` (`qs-core.log.<date>.txt`), `dapp-logs`.

## 1. Build and start the containers

```bash
sudo apt-get install -y docker-compose-v2      # Docker is installed from the Ubuntu packages
git clone https://github.com/quantag/qdb-qscore.git && cd qdb-qscore/docker
docker compose build                           # QSCore compiles for ~10 minutes the first time
docker compose up -d
docker compose ps                              # dapp "healthy"
curl -s http://127.0.0.1:8150/health           # {"status":0}
docker compose exec qscore sh -c 'cat /opt/qscore/VERSION; tail -3 qs-core.log.*'
```

While another QSCore on this host uses 5555/5556 (`qscore.service`, `/home/admin/qdb`),
start on other ports for the test: `.env` with `QSCORE_DAP_PORT=6555` and
`QSCORE_WS_PORT=6556` (see `.env.example`), then `docker compose up -d`.

## 2. Apache

Until the DNS switch Apache uses copies of the old server's Let's Encrypt certificates
(valid until March 2027). On the old server:

```bash
sudo tar czhf /tmp/le-certs.tgz -C /etc/letsencrypt/live cryspprod3.quantag-it.com node3.quantag-it.com
sudo chmod 644 /tmp/le-certs.tgz
```

On cloud.quantag-it.com (in `qdb-qscore/docker`):

```bash
scp <user>@78.47.44.63:/tmp/le-certs.tgz /tmp/
sudo mkdir -p /etc/ssl/quantag-debugger && sudo tar xzf /tmp/le-certs.tgz -C /etc/ssl/quantag-debugger
sudo chown -R root:root /etc/ssl/quantag-debugger && sudo chmod 600 /etc/ssl/quantag-debugger/*/privkey.pem
rm /tmp/le-certs.tgz                           # and on the old server: sudo rm /tmp/le-certs.tgz

sudo cp apache/quantag-debugger.conf /etc/apache2/sites-available/
sudo a2enmod ssl proxy proxy_http proxy_wstunnel rewrite headers
sudo a2ensite quantag-debugger
sudo apache2ctl configtest && sudo systemctl reload apache2
sudo ss -tlnp | grep ':444 '                   # apache2 listens on 444
```

## 3. Test before the DNS switch

On the Mac, point the names to the new server only for this computer:

```bash
echo "116.203.230.46 cryspprod3.quantag-it.com node3.quantag-it.com" | sudo tee -a /etc/hosts
sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder
curl https://cryspprod3.quantag-it.com:444/api2/health        # {"status":0}, valid certificate
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://cryspprod3.quantag-it.com:444/api3/dec   # not 5xx: the old server answers
nc -vz node3.quantag-it.com 5555                              # or 6555 with the test ports
```

In VS Code (Developer: Reload Window first; with the test ports set `"debug.server"`
and `"run.server"` in the workspace `config.json` to `node3.quantag-it.com:6555`): Debug
and Run a QASM sample and a Qiskit sample (`sampleWorkspace/qiskit-tutorials`).
On the server `docker compose logs dapp | grep Session` shows the upload; the Debug
Console shows `QSCORE v<version>`. Then remove the line from `/etc/hosts` on the Mac and
the test ports from `config.json`.

## 4. Go live

1. QSCore on 5555/5556: stop the other QSCore of this host (`qscore.service`) once its
   owner agrees, remove the test ports from `.env`, `docker compose up -d`.
2. A day before: lower the TTL of the A records `cryspprod3` and `node3` to 300 s.
3. Change both A records to 116.203.230.46. Check: `dig +short cryspprod3.quantag-it.com @1.1.1.1`.
4. Own certificates for this server (port 80 of both names serves `/var/www/html`):

   ```bash
   for n in cryspprod3.quantag-it.com node3.quantag-it.com; do
     sudo certbot certonly --webroot -w /var/www/html -d $n --deploy-hook "systemctl reload apache2"
   done
   sudo sed -i 's#/etc/ssl/quantag-debugger/#/etc/letsencrypt/live/#' /etc/apache2/sites-available/quantag-debugger.conf
   sudo apache2ctl configtest && sudo systemctl reload apache2
   sudo rm -rf /etc/ssl/quantag-debugger
   ```

5. Check again as in step 3 (without `/etc/hosts`).

The old server keeps running the services that are not moved yet; Apache forwards to it
by IP and verifies its certificate against the system CAs. After the switch certbot on
the old server can no longer renew `cryspprod3` and `node3` (the names point here), so
those services must move before its certificates expire (March 2027).

Rollback: the A records back to 78.47.44.63 (QSCore and dapp still run there).

## Updates

```bash
cd qdb-qscore && git pull
cd docker && docker compose build qscore dapp && docker compose up -d
```

- `qscore/QSCore.ini` is mounted: after a change `docker compose restart qscore`.
  `log.level=2` shows sessions and executor calls (keep 1 normally).
- When the Python executor moves to Docker: `python.exec.endpoint=http://executor:5000/dec`
  and its route in `apache/quantag-debugger.conf`.
- Apache config: edit the copy in `/etc/apache2/sites-available/` and this file together;
  `sudo apache2ctl configtest && sudo systemctl reload apache2`.
- Logs: `docker compose logs qscore dapp`; Apache: `/var/log/apache2/quantag-debugger-*.log`.
- Disk: `docker system df`; old images `docker image prune`.
