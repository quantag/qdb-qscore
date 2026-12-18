from flask import Flask, request, jsonify
import base64
import logging
import datetime
import os
import sys
import subprocess

from flask_cors import CORS

app = Flask(__name__)

# Seconds a script may run (CUDA-Q compiles kernels at run time, the first import is slow)
EXEC_TIMEOUT = int(os.environ.get("QDB_DECOM_TIMEOUT", "120"))
CORS(app)
logging.basicConfig(filename='logs/app.log', level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": 0}), 200

@app.route("/dec", methods=["POST"])
def dec():
    try:
        data = request.get_json(force=True)
        if not data or "src" not in data:
            return jsonify({"status": 2, "err": "Missing 'src' field"}), 200

        # Decode source code
        src_b64 = data["src"]
        decoded_bytes = base64.b64decode(src_b64)
        decoded_text = decoded_bytes.decode("utf-8", errors="replace")

        logging.info(f"Incoming script:\n{decoded_text}")

        # Optional env parameter: folder of venv, for example "../.venv"
        # Desktop sessions (QSCore on the server, docker/executor) send no env: with
        # QDB_DECOM_DEFAULT_ENV set they also run in a separate python (CUDA-Q needs a file,
        # the timeout applies, no state shared between programs)
        env_folder = data.get("env") or os.environ.get("QDB_DECOM_DEFAULT_ENV")

        # --------------------------------------------------------------
        # Case 1: no env provided -> keep old behavior with in-process exec
        # --------------------------------------------------------------
        if not env_folder:
            logging.info("No env provided, using in-process exec() (legacy mode)")

            loc = {}
            exec(decoded_bytes, globals(), loc)
            result = loc.get("code777")

            if result is not None:
                encoded_result = base64.b64encode(str(result).encode()).decode()
                logging.info(f"Execution result: {result}")
                return jsonify({"status": 0, "res": encoded_result}), 200
            else:
                logging.error("Expected result was not found (code777 is None)")
                return jsonify(
                    {"status": 1, "err": "Expected result was not found"}
                ), 200

        # --------------------------------------------------------------
        # Case 2: env provided -> run code in a separate python from this venv
        # --------------------------------------------------------------
        # env_folder may be relative, for example "../.venv"
        venv_path = os.path.abspath(env_folder)
        logging.info(f"env provided: {env_folder}, resolved venv: {venv_path}")

        # Check that venv folder exists
        if not os.path.isdir(venv_path):
            err = f"Env folder does not exist: {venv_path}"
            logging.error(err)
            return jsonify({"status": 2, "err": err}), 200

        python_bin = os.path.join(venv_path, "bin", "python")
        logging.info(f"Using python interpreter: {python_bin}")

        # Check that python interpreter exists inside venv
        if not os.path.exists(python_bin):
            err = (
                f"Python interpreter not found in env '{env_folder}' "
                f"(expected {python_bin})"
            )
            logging.error(err)
            return jsonify({"status": 2, "err": err}), 200

        # Build wrapper code:
        # - execute original script
        # - then read globals()["code777"] and write it to stdout
        wrapper_code = (
            decoded_text
            + "\n\n"
            "import sys\n"
            "result = globals().get('code777', None)\n"
            "sys.stdout.write('' if result is None else str(result))\n"
        )

        # Save the script to a file and run that file (also kept for logging / debugging).
        # Running from a file (not stdin) is required by CUDA-Q: @cudaq.kernel reads the
        # kernel source with inspect, which fails for code read from stdin. Tracebacks
        # also get real line numbers.
        timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        script_filename = os.path.abspath(f"scripts/script{timestamp}.py")
        os.makedirs(os.path.dirname(script_filename), exist_ok=True)
        with open(script_filename, "w", encoding="utf-8") as f:
            f.write(wrapper_code)

        proc = subprocess.run(
            [python_bin, script_filename],
            text=True,
            capture_output=True,
            timeout=EXEC_TIMEOUT,
        )

        if proc.returncode != 0:
            err = (
                f"Python exited with code {proc.returncode}: "
                f"{proc.stderr.strip()}"
            )
            logging.error(err)
            return jsonify({"status": 2, "err": err}), 200

        result_text = proc.stdout
        if not result_text:
            logging.error(
                "Expected result was not found (code777 missing or empty in env mode)"
            )
            return jsonify(
                {"status": 1, "err": "Expected result was not found"}
            ), 200

        encoded_result = base64.b64encode(result_text.encode()).decode()
        logging.info(f"Execution result (env mode): {result_text}")
        return jsonify({"status": 0, "res": encoded_result}), 200

    except Exception as e:
        logging.exception("An error occurred in /dec")
        return jsonify({"status": 2, "err": str(e)}), 200


@app.route('/dec2', methods=['POST'])
def dec2():
    try:
        data = request.json
        decodedSrc = base64.b64decode(data['src'])
        logging.info(f"Incoming script: {decodedSrc.decode()}")

        timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        script_filename = f"scripts/script{timestamp}.py"
        with open(script_filename, 'w') as f:
            f.write(decodedSrc.decode())

        loc = {}
        exec(decodedSrc, globals(), loc)
        result = loc.get('code777')
        if result is not None:
            encoded_result = base64.b64encode(str(result).encode()).decode()
            logging.info(f"Execution result: {result}")
            return jsonify({'status':0,'res': encoded_result})
        else:
            logging.error('Expected result was not found')
            return jsonify({'status':1,'err':'Expected result was not found'})
    except Exception as e:
        logging.error(f"An error occurred: {str(e)}")
        return jsonify({'status':2,'err': str(e)})


# ---------------------------------------------------------------------------------------------
# C programs with QNative circuits (QSCore, code type "C (QNative)"): the program is built with
# QNative's qarm-cc and run in gdb to its end; every circuit it runs comes back as one OpenQASM 2.0
# program with the C line of every statement (qarm-debug --qasm). QSCore sends the path of the
# file in the upload session; the answer is qarm-debug's JSON as it is:
#   {"status": 0, "qasm", "lines", "runs", "notes", "output"} or {"status": 1, "error"}
QNATIVE_DEBUG = os.environ.get("QNATIVE_DEBUG", "qarm-debug")
QNATIVE_ROOTS = [r for r in os.environ.get("QNATIVE_SOURCE_ROOTS", "/var/dap").split(":") if r]


def _inside(path, roots):
    real = os.path.realpath(path)
    return any(real == os.path.realpath(r) or real.startswith(os.path.realpath(r) + os.sep) for r in roots)


@app.route("/qnative", methods=["POST"])
def qnative():
    try:
        data = request.get_json(force=True) or {}
        path = data.get("path")
        if not isinstance(path, str) or not path:
            return jsonify({"status": 1, "error": "Missing 'path' field"}), 200
        if not _inside(path, QNATIVE_ROOTS) or not os.path.isfile(path):
            return jsonify({"status": 1, "error": "No such program: " + os.path.basename(path)}), 200
        try:
            runs = max(1, min(256, int(data.get("runs", 64))))
        except (TypeError, ValueError):
            runs = 64
        logging.info(f"QNative C program {path}, {runs} runs")
        env = dict(os.environ, QARM_QASM_TIMEOUT=str(max(10, EXEC_TIMEOUT - 10)), TMPDIR="/tmp")
        proc = subprocess.run(
            [QNATIVE_DEBUG, "--qasm", "--runs", str(runs), path],
            text=True, capture_output=True, timeout=EXEC_TIMEOUT, env=env, cwd=os.path.dirname(path) or "/tmp",
        )
        out = proc.stdout.strip()
        if not out.startswith("{"):
            err = (proc.stderr or proc.stdout).strip()[-2000:] or f"{QNATIVE_DEBUG} exited with code {proc.returncode}"
            logging.error(err)
            return jsonify({"status": 1, "error": err}), 200
        return app.response_class(out, status=200, mimetype="application/json")
    except subprocess.TimeoutExpired:
        return jsonify({"status": 1, "error": f"the program did not end within {EXEC_TIMEOUT} s"}), 200
    except FileNotFoundError:
        return jsonify({"status": 1, "error": f"QNative is not installed on this server ({QNATIVE_DEBUG})"}), 200
    except Exception as e:
        logging.exception("An error occurred in /qnative")
        return jsonify({"status": 1, "error": str(e)}), 200


# ---------------------------------------------------------------------------------------------
# QSCore as a gdb server (GdbGateway in QSCore): the program is built with qarm-cc --debug and
# started under gdbserver on a port of this container; QSCore passes the gdb remote protocol from
# its public port through to it. gdbserver serves one connection (--once) and ends after
# "timeout" seconds; /gdbserver/stop ends it before.
#   POST /gdbserver {"path", "port"?: the same port again, "timeout"?} -> {"status": 0, "port"}
#   POST /gdbserver/stop {"port"} -> {"status": 0}
GDBSERVER = os.environ.get("QNATIVE_GDBSERVER", "gdbserver")
QNATIVE_CC = os.environ.get("QNATIVE_CC", "qarm-cc")
GDB_PORTS = range(7100, 7200)
GDB_DIR = os.path.join(os.environ.get("TMPDIR", "/tmp"), "gdbserver")


def _pid_file(port):
    return os.path.join(GDB_DIR, "%d.pid" % port)


def _stop_gdbserver(port):
    import signal
    try:
        with open(_pid_file(port)) as f:
            pid = int(f.read().strip())
        os.killpg(pid, signal.SIGKILL)
    except (OSError, ValueError):
        pass
    try:
        os.unlink(_pid_file(port))
    except OSError:
        pass


def _port_free(port):
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


@app.route("/gdbserver", methods=["POST"])
def gdbserver():
    import random, time
    try:
        data = request.get_json(force=True) or {}
        path = data.get("path")
        if not isinstance(path, str) or not path or not _inside(path, QNATIVE_ROOTS) or not os.path.isfile(path):
            return jsonify({"status": 1, "error": "No such program: " + os.path.basename(str(path))}), 200
        try:
            timeout = max(60, min(3600, int(data.get("timeout", 900))))
        except (TypeError, ValueError):
            timeout = 900
        os.makedirs(GDB_DIR, exist_ok=True)
        port = data.get("port")
        if isinstance(port, int) and port in GDB_PORTS:
            _stop_gdbserver(port)
        else:
            free = [p for p in GDB_PORTS if not os.path.exists(_pid_file(p)) and _port_free(p)]
            if not free:
                return jsonify({"status": 1, "error": "no free port for gdbserver"}), 200
            port = random.choice(free)
        work = os.path.join(GDB_DIR, str(port))
        os.makedirs(work, exist_ok=True)
        program = os.path.join(work, os.path.splitext(os.path.basename(path))[0])
        cc = subprocess.run([QNATIVE_CC, "--debug", path, "-o", program], text=True, capture_output=True,
                            timeout=120, cwd=os.path.dirname(path))
        if cc.returncode != 0:
            return jsonify({"status": 1, "error": os.path.basename(path) + " does not compile:\n" +
                            (cc.stderr or cc.stdout)[-3000:]}), 200
        log = open(os.path.join(work, "gdbserver.log"), "w")
        proc = subprocess.Popen(["timeout", str(timeout), GDBSERVER, "--once", "0.0.0.0:%d" % port, program],
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                cwd=os.path.dirname(path), start_new_session=True)
        with open(_pid_file(port), "w") as f:
            f.write(str(proc.pid))
        for _ in range(50):                                  # until gdbserver listens
            if proc.poll() is not None:
                with open(os.path.join(work, "gdbserver.log")) as f:
                    return jsonify({"status": 1, "error": "gdbserver ended: " + f.read()[-2000:]}), 200
            with open(os.path.join(work, "gdbserver.log")) as f:     # a probe would take its one connection
                if "Listening on port" in f.read():
                    break
            time.sleep(0.1)
        logging.info(f"gdbserver for {path} on port {port}, {timeout} s")
        return jsonify({"status": 0, "port": port}), 200
    except FileNotFoundError as e:
        return jsonify({"status": 1, "error": f"not installed on this server: {e.filename}"}), 200
    except Exception as e:
        logging.exception("An error occurred in /gdbserver")
        return jsonify({"status": 1, "error": str(e)}), 200


@app.route("/gdbserver/stop", methods=["POST"])
def gdbserver_stop():
    data = request.get_json(force=True) or {}
    port = data.get("port")
    if isinstance(port, int) and port in GDB_PORTS:
        _stop_gdbserver(port)
    return jsonify({"status": 0}), 200

if __name__ == '__main__':
    app.run(port=5000)