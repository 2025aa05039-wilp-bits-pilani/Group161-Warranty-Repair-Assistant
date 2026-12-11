"""Resolve generated output locations outside the application repository."""

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACTS_ROOT = PROJECT_ROOT.parent / "RepairDesk-Submission"


def external_directory(value=None, *, category=None):
    """Reject repository-local paths, including symlinks resolving into it."""
    selected = value if value is not None else os.environ.get(
        "REPAIRDESK_ARTIFACTS_DIR", DEFAULT_ARTIFACTS_ROOT
    )
    destination = Path(selected).expanduser().resolve()
    if value is None and category:
        destination /= category
    destination = destination.resolve()
    if destination == PROJECT_ROOT or PROJECT_ROOT in destination.parents:
        raise ValueError("Generated output must be outside the RepairDesk project folder.")
    return destination
