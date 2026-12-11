"""Package application source only, writing the ZIP outside the repository."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts._artifacts import external_directory  # noqa: E402

REQUIRED_FILES = (
    "app.py", "README.md", "AGENTS.md", ".gitignore", "pytest.ini",
    "requirements.txt", "requirements-dev.txt", "requirements-lock.txt",
    ".streamlit/config.toml", "assets/portal.css",
    "repairdesk/__init__.py", "repairdesk/ui.py", "repairdesk/dialogue.py",
    "repairdesk/nlu.py", "repairdesk/services.py", "repairdesk/storage.py",
    "repairdesk/paths.py",
    "data/products.json", "data/warranty_policy.json", "data/pickup_slots.json",
    "scripts/local_server.py", "scripts/check_startup.py", "scripts/evaluate.py",
    "scripts/package_app.py", "scripts/_artifacts.py", ".github/workflows/checks.yml",
)
SOURCE_DIRECTORIES = ("repairdesk", "assets", "data", "tests", "scripts", ".streamlit", ".github")
EXCLUDED_PARTS = {"__pycache__", ".pytest_cache", ".git", ".venv", ".idea", ".local-run", ".local-data"}
EXCLUDED_SUFFIXES = {".pyc", ".doc", ".docx", ".pdf", ".ppt", ".pptx", ".odt", ".zip", ".sqlite3"}


def source_files():
    files = set()
    for name in REQUIRED_FILES:
        path = ROOT / name
        if not path.is_file() or path.is_symlink():
            raise FileNotFoundError(f"Required application file is missing: {name}")
        files.add(path)
    for directory in SOURCE_DIRECTORIES:
        for path in (ROOT / directory).rglob("*"):
            relative = path.relative_to(ROOT)
            if (not path.is_file() or path.is_symlink()
                    or EXCLUDED_PARTS.intersection(relative.parts)
                    or path.suffix.lower() in EXCLUDED_SUFFIXES
                    or path.name == ".DS_Store" or path.name.startswith(".env")):
                continue
            files.add(path)
    return sorted(files)


def main(output_dir=None):
    destination = external_directory(output_dir, category="packages")
    files = source_files()
    destination.mkdir(parents=True, exist_ok=True)
    manifest = {
        "description": "RepairDesk application source. Generated reports, runtime data and submission documents are excluded.",
        "files": [
            {"path": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in files
        ],
    }
    archive = destination / "RepairDesk-App.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        for path in files:
            bundle.write(path, "RepairDesk/" + path.relative_to(ROOT).as_posix())
        bundle.writestr("RepairDesk/source-manifest.json", json.dumps(manifest, indent=2) + "\n")
    with ZipFile(archive) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError("Archive integrity check failed")
    print(f"Created {archive}: {len(files) + 1} files, {archive.stat().st_size:,} bytes.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", help="External folder for the application ZIP")
    arguments = parser.parse_args()
    try:
        raise SystemExit(main(arguments.output_dir))
    except ValueError as exc:
        parser.error(str(exc))
