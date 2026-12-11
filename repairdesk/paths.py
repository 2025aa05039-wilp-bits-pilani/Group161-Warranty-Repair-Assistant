"""Application resource paths, independent of the working directory."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
ASSETS_DIR = PROJECT_ROOT / "assets"
DEFAULT_DATABASE = PROJECT_ROOT / ".local-data" / "repairs.sqlite3"
