"""Start, inspect or stop this project's local-only Streamlit server.

Usage: python scripts/local_server.py start|status|stop
"""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
RUN_DIR = ROOT / ".local-run"
STATE = RUN_DIR / "server.json"
URL = "http://127.0.0.1:8501"


def recorded_server():
    try:
        record = json.loads(STATE.read_text())
        process = subprocess.run(["ps", "-p", str(record["pid"]), "-o", "command="], capture_output=True, text=True, check=False)
        command = process.stdout
        if "streamlit" in command and str(ROOT / "app.py") in command:
            return record
    except (OSError, ValueError, KeyError):
        pass
    return None


def ready():
    try:
        with urlopen(URL, timeout=1) as response:
            return response.status == 200
    except (URLError, TimeoutError):
        return False


def main(action):
    server = recorded_server()
    if action == "status":
        print(json.dumps({"running": bool(server) and ready(), "url": URL, "pid": server["pid"] if server else None}))
        return 0 if server and ready() else 1
    if action == "stop":
        if server:
            os.kill(server["pid"], signal.SIGTERM)
            print(f"Stopped local server {server['pid']}.")
        else:
            print("No running server recorded for this project.")
        STATE.unlink(missing_ok=True)
        return 0
    if action != "start":
        print("Usage: python scripts/local_server.py start|status|stop", file=sys.stderr)
        return 2
    if server and ready():
        print(f"Already running: {URL} (PID {server['pid']})")
        return 0
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8501)) == 0:
            print("Port 8501 is already in use. Stop the existing process or run Streamlit manually on another port.", file=sys.stderr)
            return 1
    RUN_DIR.mkdir(exist_ok=True)
    command = [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
               "--server.headless=true", "--server.address=127.0.0.1", "--server.port=8501",
               "--browser.gatherUsageStats=false", "--server.fileWatcherType=none"]
    with (RUN_DIR / "server.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    STATE.write_text(json.dumps({"pid": process.pid, "url": URL}, indent=2) + "\n")
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and process.poll() is None:
        if ready():
            print(f"Running: {URL} (PID {process.pid})")
            return 0
        time.sleep(0.2)
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=5)
    STATE.unlink(missing_ok=True)
    print("Server did not start. See .local-run/server.log.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
