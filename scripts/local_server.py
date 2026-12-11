"""Manage the local Streamlit server on Windows, macOS and Linux.

Usage: python scripts/local_server.py start|status|stop
"""

import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import psutil


ROOT = Path(__file__).resolve().parents[1]
RUN_DIR = ROOT / ".local-run"
STATE = RUN_DIR / "server.json"
URL = "http://127.0.0.1:8501"


def recorded_process():
    """Check the app path, address and start time before managing a PID.

    Older records without a start time are accepted only when the complete app
    path and local address/port match. New records also guard against PID reuse.
    """
    try:
        record = json.loads(STATE.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or type(record.get("pid")) is not int or record["pid"] <= 0:
            return None
        process = psutil.Process(record["pid"])
        command = process.cmdline()
        if (len(command) < 5 or command[1:4] != ["-m", "streamlit", "run"]
                or Path(command[4]).resolve() != ROOT / "app.py"
                or "--server.address=127.0.0.1" not in command
                or "--server.port=8501" not in command):
            return None
        if "created_time" in record and abs(float(record["created_time"]) - process.create_time()) > 0.001:
            return None
        return process
    except (OSError, ValueError, TypeError, psutil.Error):
        return None


def ready():
    try:
        with urlopen(URL + "/_stcore/health", timeout=1) as response:
            return response.status == 200
    except (URLError, OSError, TimeoutError):
        return False


def launch_options():
    """Detach without depending on a platform-specific shell command."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def stop_process(process):
    """Wait for shutdown; escalate only for the verified process."""
    try:
        process.terminate()
        try:
            process.wait(timeout=5)
        except psutil.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    except psutil.NoSuchProcess:
        pass


def start_server():
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8501)) == 0:
            print("Port 8501 is already in use. Stop its server or choose another port with Streamlit.", file=sys.stderr)
            return 1
    RUN_DIR.mkdir(exist_ok=True)
    command = [
        sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
        "--server.headless=true", "--server.address=127.0.0.1", "--server.port=8501",
        "--browser.gatherUsageStats=false", "--server.fileWatcherType=none",
    ]
    with (RUN_DIR / "server.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, **launch_options(),
        )
    started = False
    try:
        identity = psutil.Process(process.pid)
        STATE.write_text(json.dumps({
            "pid": process.pid, "created_time": identity.create_time(), "url": URL,
        }, indent=2) + "\n", encoding="utf-8")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and process.poll() is None:
            if ready():
                started = True
                print(f"Running: {URL} (PID {process.pid})")
                return 0
            time.sleep(0.2)
    finally:
        if not started:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            STATE.unlink(missing_ok=True)
    print("Server did not start. See .local-run/server.log.", file=sys.stderr)
    return 1


def main(action):
    if action not in {"start", "status", "stop"}:
        print("Usage: python scripts/local_server.py start|status|stop", file=sys.stderr)
        return 2
    try:
        process = recorded_process()
        if action == "status":
            running = process is not None and ready()
            print(json.dumps({"running": running, "url": URL, "pid": process.pid if process else None}))
            return 0 if running else 1
        if action == "stop":
            if process:
                stop_process(process)
                print(f"Stopped local server {process.pid}.")
            else:
                print("No matching server recorded for this project.")
            STATE.unlink(missing_ok=True)
            return 0
        if process:
            if ready():
                print(f"Already running: {URL} (PID {process.pid})")
                return 0
            print("The recorded server is not ready. Stop it before starting again.", file=sys.stderr)
            return 1
        return start_server()
    except (OSError, psutil.Error) as exc:
        print(f"Server management failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
