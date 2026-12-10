"""A real uvicorn process on 127.0.0.1 for the slow campaign tests (races, crash recovery).
Same pattern as tests/e2e/conftest.py: empty API keys, a data folder of the caller's choosing, nothing
leaves the machine. Not a test module."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, data_dir: Path, **env):
        self.data_dir = Path(data_dir)
        self.env = {**os.environ, "DATA_DIR": str(self.data_dir), "TTS_ENGINE": "browser", "PAPER_BUILDER": "1",
                    "GROQ_API_KEY": "", "ANTHROPIC_API_KEY": "", "WISPR_API_KEY": "", "PYTHONUNBUFFERED": "1",
                    **{k: str(v) for k, v in env.items()}}
        self.proc = None
        self.base = ""
        self.log_path = self.data_dir.parent / (self.data_dir.name + ".server.log")

    def start(self, timeout=60):
        port = free_port()
        self.base = f"http://127.0.0.1:{port}"
        log = open(self.log_path, "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port",
                                      str(port), "--log-level", "warning"], cwd=REPO, env=self.env, stdout=log,
                                     stderr=subprocess.STDOUT)
        log.close()
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("the server exited: " + self.log_path.read_text(errors="replace")[-800:])
            try:
                if urllib.request.urlopen(self.base + "/healthz", timeout=1).status == 200:
                    return self
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("the server did not start in time")

    def kill(self):
        """SIGKILL: no clean-up of any kind, like a power cut for the process."""
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGKILL)
            self.proc.wait(10)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def log_text(self) -> str:
        return self.log_path.read_text(errors="replace") if self.log_path.exists() else ""

    def __enter__(self):
        return self.start()

    def __exit__(self, *a):
        self.stop()


def verify_backup(path, *args):
    """tools/verify_backup.py as a subprocess, with --json: (exit code, list of rows)."""
    p = subprocess.run([sys.executable, str(REPO / "tools" / "verify_backup.py"), str(path), "--json", *args],
                       capture_output=True, text=True, cwd=REPO)
    rows = json.loads(p.stdout) if p.stdout.strip() else []
    return p.returncode, rows
