"""Run a temporary, isolated, unprivileged instance of the packaged app."""
from pathlib import Path
import json
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def smoke(exe, core):
    web, mixed, control = port(), port(), port()
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{web}/" + path, data,
                                     {"X-Mihomo-Web": "mihomo", "Content-Type": "application/json"})
        with client.open(req, timeout=20) as response:
            return response.read()

    with tempfile.TemporaryDirectory() as state:
        proc = subprocess.Popen([str(exe), "--binary", core, "--state", state, "--port", str(web),
                                 "--mixed-port", str(mixed), "--controller-port", str(control)])
        started = False
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError("Web process exited")
                try:
                    assert b"Manta" in call("")
                    break
                except OSError:
                    time.sleep(.2)
            assert b"<svg" in call("manta.svg")
            row = json.loads(call("api/profiles", {"text": "rules: ['MATCH,DIRECT']"}))
            call("api/profiles/" + row["id"] + "/activate", {})
            call("api/engine/start", {})
            started = True
            assert json.loads(call("api/overview"))["running"]
            print("Packaged web, profile validation and core startup passed")
        finally:
            try:
                if started:
                    call("api/engine/stop", {})
            finally:
                if __import__('os').name == 'nt':
                    subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], check=False)
                else:
                    proc.terminate()
                proc.wait(timeout=20)


if __name__ == "__main__":
    smoke(next(Path("dist").glob("manta-*")), shutil.which("mihomo"))
