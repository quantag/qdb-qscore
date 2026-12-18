# Debugger backend in Docker

QSCore, dapp (the upload service) and the HTTP services of the VS Code extension in Docker on
cloud.quantag-it.com (116.203.230.46), with Apache of that server in front. From
version 1.0.43 the extension uses this server instead of cryspprod3 / node3:

| Address used by the extension | Goes to |
| --- | --- |
| `cloud.quantag-it.com:5555` (DAP) | container `qscore` (port published by Docker) |
| `https://cloud.quantag-it.com:444/files/...` | Apache, then container `dapp` (127.0.0.1:8150) |
| `https://cloud.quantag-it.com:444/qscore-ws` | Apache, then the QSCore WebSocket (127.0.0.1:5556) |
| `https://cloud.quantag-it.com:444/pyzx/...` | Apache, then container `pyzx` (127.0.0.1:5037, code `scripts/pyzx`) |
| `https://cloud.quantag-it.com:444/transpile/...` | Apache, then container `q3d` (127.0.0.1:5036, code `scripts/q3d`) |
| `https://cloud.quantag-it.com:444/guppy/...` | Apache, then container `guppy` (127.0.0.1:5038, code `scripts/guppy`) |
| `https://cloud.quantag-it.com:444/cudaq/...` | Apache, then container `cudaq` (127.0.0.1:5040, code `scripts/cudaq-srv`) |
| `https://cloud.quantag-it.com:444/qec/...` | Apache, then container `qec` (127.0.0.1:5042, code `scripts/qec_transform`) |
| `https://cloud.quantag-it.com:444/auth/...` | Apache, then container `gauth` (127.0.0.1:5020, code `scripts/gauth`) |
| anything else on `:444` | 404 |

QSCore calls the Python executor (container `executor`, code `scripts/qdb-decom/app.py`, the same
executor as in Coder workspaces) over
the internal Docker network `executor` (`python.exec.endpoint=http://executor:5000/dec` in
`qscore/QSCore.ini`). The executor runs user code: it has no published port, no internet
access (`internal: true`), a read-only file system and limits. Every program runs in its own
python process (`QDB_DECOM_DEFAULT_ENV=/opt/venv`) and is killed after 170 s
(`QDB_DECOM_TIMEOUT`; QSCore waits 180 s). Packages: `scripts/qdb-decom/reqs-desktop.txt`, the
versions of the Studio samples (qiskit 2.5.2, CUDA-Q 0.16): Qiskit, Tket and CUDA-Q (Python)
programs debug on the desktop like in Studio IDE. CUDA-Q C++ (`.cpp`) is translated to OpenQASM
inside the QSCore container (`cudaq-cpp-qasm` with the CUDA-Q tools in `/opt/cudaq`,
`cpp.qasm.tool` in `qscore/QSCore.ini`; compile only, the program does not run), as in Studio IDE. It reads the upload sessions (`dap`,
read-only: the program runs from its file, with its local imports and data files) and writes
circuit images and TKET HTML renders to `/var/dap/images` (dapp serves them to the extension),
so it runs as uid 10001 like dapp.

C programs with QNative circuits (`.c` with `#include "qarm.h"`, code type "C (QNative)") are
built and run on the executor too, because the program runs: QSCore posts the path of the file in
the upload session to `/qnative` (`qnative.exec.endpoint` in `qscore/QSCore.ini`), and the executor
runs QNative's `qarm-debug --qasm` (installed from the Linux release of
github.com/quantag/qnative-releases into `/opt/qnative` when the image is built, with gcc and gdb).
It builds the program with `qarm-cc --debug`, runs it in gdb to its end and returns every circuit
the program ran (at most `qnative.runs`, 64) as one OpenQASM 2 program with the C line of every
gate; QSCore then steps through it on qpp as for CUDA-Q C++. What the program printed appears in
the Debug Console. It needs QNative 1.20 or newer: the image build prints a warning with an older
release (`docker compose build --build-arg QNATIVE_VERSION=v1.20.0 executor` to pin one).

QSCore is also a gdb server for these programs, for any gdb or lldb: a launch with `"gdbServer": true`
(the extension's command **Quantag Studio: Start gdb Server**) makes the executor build the program
and start it under `gdbserver` (`POST /gdbserver`, ports 7100-7199 inside the executor), and QSCore
passes the gdb remote protocol through one of its public ports 5560-5579 (`gdb.ports`, published in
`docker-compose.yml`; open them in the firewall). The Debug Console shows
`gdb -ex "target remote cloud.quantag-it.com:<port>"`. Only the address the VS Code session came
from may connect (`gdb.check.ip`), the port closes when the session is stopped or after
`gdb.timeout` seconds (900), and after gdb disconnects the program is started again for the next
connection. The protocol has no login and no encryption of its own: the IP check and the short
lifetime are its protection, and the program runs in the executor's sandbox (no internet,
read-only file system).

Nothing goes to the old server (cryspprod3) any more; older extension versions still use it.

Moving another service later: add its container to `docker-compose.yml` and change the
target of its name in `apache/quantag-debugger.conf` from the old server to the
container. The extension does not change.

Volumes: `dap` (upload sessions `/var/dap/<session>`, dapp writes and QSCore reads; both
must be on this host), `qscore-logs` (`qs-core.log.<date>.txt`), `dapp-logs`, `pyzx-logs`
(`app.log` and every input / optimized QASM), `pyzx-qasm`, `guppy-logs` (`service.log` and every
uploaded source).

guppy and cudaq run user code: their containers have no secrets and no shared volumes, and
have memory, CPU and process limits. The cudaq and qec images are large (about 4 GB: the
NVIDIA libraries of CUDA-Q); they run on the CPU (`qpp-cpu`), no GPU needed.

Secrets are files on the host, mounted read-only, never in the images or in git:

| File on the host | Service | What |
| --- | --- | --- |
| `/opt/quantag/secrets/qiskit-ibm.json` (`Q3D_IBM_ACCOUNT` in `.env`) | q3d | IBM Quantum account: a copy of `~/.qiskit/qiskit-ibm.json` of the user that ran q3d on the old server (admin) |
| `/opt/quantag/secrets/client_secret.json` (`GAUTH_CLIENT_SECRET` in `.env`) | gauth | Google OAuth client: a copy of `/home/qbit/gauth/client_secret.json` of the old server. `https://cloud.quantag-it.com:444/auth/google-auth-callback` must be an Authorized redirect URI of this client (Google Cloud Console) |

## 1. Containers

```bash
# once: the IBM Quantum account of q3d (copied from the old server, see the table above)
# (owner uid 10004 = the user of the q3d container, nobody else can read it)
sudo install -d -m 711 /opt/quantag/secrets
sudo install -m 400 -o 10004 qiskit-ibm.json /opt/quantag/secrets/qiskit-ibm.json
sudo install -m 400 -o 10008 client_secret.json /opt/quantag/secrets/client_secret.json   # gauth, uid 10008

sudo apt-get install -y docker-compose-v2      # Docker is installed from the Ubuntu packages
git clone https://github.com/quantag/qdb-qscore.git && cd qdb-qscore/docker
docker compose build                           # QSCore compiles for ~10 minutes the first time (+ CUDA-Q tools, ~1.6 GB download)
docker compose up -d
docker compose ps                              # dapp "healthy"
curl -s http://127.0.0.1:8150/health           # {"status":0}
curl -s http://127.0.0.1:5037/health           # pyzx {"status":0}
curl -s http://127.0.0.1:5036/health           # q3d {"status":0}
curl -s http://127.0.0.1:5038/health           # guppy {"status":0}
curl -s http://127.0.0.1:5040/health           # cudaq {"status":0,...}
nc -z 127.0.0.1 5042 && echo qec              # qec has no /health
curl -s http://127.0.0.1:5020/health           # gauth
docker compose ps executor                     # healthy (no port: QSCore reaches it as executor:5000)
docker compose exec qscore getent hosts executor # QSCore resolves the executor
docker compose exec qscore sh -c 'cat /opt/qscore/VERSION; tail -3 qs-core.log.*'
```

## 2. Apache

```bash
sudo cp apache/quantag-debugger.conf /etc/apache2/sites-available/
sudo a2enmod ssl proxy proxy_http proxy_wstunnel
sudo a2ensite quantag-debugger
sudo apache2ctl configtest && sudo systemctl reload apache2
sudo ss -tlnp | grep ':444 '                                       # apache2
curl https://cloud.quantag-it.com:444/files/health                 # {"status":0}
curl https://cloud.quantag-it.com:444/pyzx/health                  # {"status":0}
curl https://cloud.quantag-it.com:444/transpile/samples             # the q3d samples
curl -s -o /dev/null -w '%{http_code}\n' "https://cloud.quantag-it.com:444/auth/check_token_ready?login_token=x"   # 404 {"status":"pending"}: gauth answers
curl -s -o /dev/null -w '%{http_code}\n' https://cloud.quantag-it.com:444/api3/dec                                # 404: not public
nc -vz cloud.quantag-it.com 5555                                   # succeeded
```

If the cloud provider has a firewall in front of the server, open 444, 5555 and 5556 there.

## 3. Check with the extension

Install the extension build that uses cloud.quantag-it.com (1.0.43,
`code --install-extension quantag-studio-1.0.43.vsix`) before publishing it. In
VS Code: Debug and Run a QASM sample and a Qiskit sample
(`sampleWorkspace/qiskit-tutorials`); log in (Quantag: Login) and try PyZX or Guppy once
(all of them run here); open the 3D view of a
circuit once (q3d, `/transpile`). On the server:
`docker compose logs dapp | grep Session` shows the upload, `docker compose logs qscore`
the session; the Debug Console shows `QSCORE v<version>`.

Older extension versions keep using cryspprod3 / node3 until users update, so QSCore and
dapp stay on the old server for a while.

## Updates

```bash
cd qdb-qscore && git pull
cd docker && docker compose build && docker compose up -d   # or only the changed services: build pyzx
```

- `qscore/QSCore.ini` is mounted: after a change `docker compose restart qscore`.
  `log.level=2` shows sessions and executor calls (keep 1 normally).
- Apache config: edit `apache/quantag-debugger.conf` and copy it again;
  `sudo apache2ctl configtest && sudo systemctl reload apache2`.
- Logs: `docker compose logs qscore dapp`; Apache: `/var/log/apache2/quantag-debugger-*.log`.
- Disk: `docker system df`; old images `docker image prune`.
- Rollback: the previous extension version (it uses the old server).
