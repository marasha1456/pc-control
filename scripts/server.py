"""Auto-reloading MCP stdio supervisor for pc-control.

Keeps the Antigravity stdio pipe alive while transparently killing and
respawning mcp_worker.py whenever any script in scripts/ is updated on disk
(or if the worker crashes).
"""
import atexit
import glob
import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
WORKER_PATH = os.path.join(SCRIPT_DIR, "mcp_worker.py")


def _scripts_fingerprint():
    items = []
    for path in sorted(glob.glob(os.path.join(SCRIPT_DIR, "*.py"))):
        if os.path.abspath(path) == os.path.abspath(__file__):
            continue
        try:
            st = os.stat(path)
            items.append((os.path.basename(path), st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    return tuple(items)


class WorkerSupervisor:
    def __init__(self):
        self._proc = None
        self._fp = None
        self._init_raw = None
        atexit.register(self.stop)

    def stop(self):
        proc = self._proc
        self._proc = None
        if not proc:
            return
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=0.6)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass

    def _spawn(self):
        self.stop()
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONUTF8"] = "1"
        self._proc = subprocess.Popen(
            [sys.executable, WORKER_PATH],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            env=env,
        )
        self._fp = _scripts_fingerprint()

    def ensure_fresh(self, replay_init=True):
        fp = _scripts_fingerprint()
        needs_restart = (self._proc is None) or (self._proc.poll() is not None) or (fp != self._fp)
        if not needs_restart:
            return
        self._spawn()
        if replay_init and self._init_raw:
            self._proc.stdin.write(self._init_raw)
            self._proc.stdin.flush()
            self._proc.stdout.readline()  # discard internal init reply

    def forward(self, raw_line, is_notification=False, is_init=False):
        if is_init:
            self._init_raw = raw_line
            self.ensure_fresh(replay_init=False)
        else:
            self.ensure_fresh(replay_init=True)
        self._proc.stdin.write(raw_line)
        self._proc.stdin.flush()
        if is_notification:
            return None
        resp = self._proc.stdout.readline()
        if not resp:
            # Worker exited unexpectedly mid-request; respawn once and retry.
            self._spawn()
            if not is_init and self._init_raw:
                self._proc.stdin.write(self._init_raw)
                self._proc.stdin.flush()
                self._proc.stdout.readline()
            self._proc.stdin.write(raw_line)
            self._proc.stdin.flush()
            resp = self._proc.stdout.readline()
        return resp


def main():
    sup = WorkerSupervisor()
    try:
        for raw in sys.stdin.buffer:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except Exception:
                continue
            req_id = msg.get("id")
            method = msg.get("method", "")
            payload = (line + b"\n")
            resp = sup.forward(payload, is_notification=(req_id is None), is_init=(method == "initialize"))
            if resp:
                sys.stdout.buffer.write(resp)
                sys.stdout.buffer.flush()
            elif req_id is not None:
                err = (json.dumps({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": "pc-control worker failed to respond"}}) + "\n").encode("utf-8")
                sys.stdout.buffer.write(err)
                sys.stdout.buffer.flush()
    finally:
        sup.stop()


if __name__ == "__main__":
    main()
