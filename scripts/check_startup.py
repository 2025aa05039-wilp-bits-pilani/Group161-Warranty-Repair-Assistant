"""Start the real local server, check HTTP startup, then stop it cleanly."""

import argparse
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts._artifacts import external_directory  # noqa: E402


def main(output_dir=None):
    output = external_directory(output_dir, category="evidence")
    output.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    command = [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
               "--server.headless=true", "--server.address=127.0.0.1",
               f"--server.port={port}", "--browser.gatherUsageStats=false"]
    status = None
    with (output / "startup_log.txt").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    with urlopen(f"http://127.0.0.1:{port}/", timeout=1) as response:
                        status = response.status
                        if status == 200:
                            break
                except (URLError, TimeoutError):
                    time.sleep(0.2)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
    result = {"passed": status == 200, "http_status": status,
              "method": "Real local Streamlit server returned its HTTP homepage; chat behavior is separately tested with AppTest.",
              "server_stopped": process.poll() is not None}
    (output / "startup.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", help="External folder for startup-check output")
    arguments = parser.parse_args()
    try:
        raise SystemExit(main(arguments.output_dir))
    except ValueError as exc:
        parser.error(str(exc))
