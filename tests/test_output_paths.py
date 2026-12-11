"""Generated files must remain outside the application repository."""

import pytest

from scripts._artifacts import PROJECT_ROOT, external_directory


@pytest.mark.parametrize("destination", [PROJECT_ROOT, PROJECT_ROOT / "evidence", PROJECT_ROOT / "exports/results"])
def test_repository_output_paths_are_rejected(destination):
    with pytest.raises(ValueError, match="outside"):
        external_directory(destination)


def test_default_output_is_a_sibling_directory(monkeypatch):
    monkeypatch.delenv("REPAIRDESK_ARTIFACTS_DIR", raising=False)
    output = external_directory(category="evidence")
    assert output == PROJECT_ROOT.parent / "RepairDesk-Submission" / "evidence"
    assert PROJECT_ROOT not in output.parents


def test_environment_cannot_redirect_outputs_into_repository(monkeypatch):
    monkeypatch.setenv("REPAIRDESK_ARTIFACTS_DIR", str(PROJECT_ROOT / "submission"))
    with pytest.raises(ValueError, match="outside"):
        external_directory(category="packages")


def test_symlink_into_repository_is_rejected(tmp_path):
    link = tmp_path / "inside-project"
    try:
        link.symlink_to(PROJECT_ROOT, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("This platform does not allow creating test symlinks.")
    with pytest.raises(ValueError, match="outside"):
        external_directory(link / "evidence")


def test_external_explicit_directory_is_used_without_creating_it(tmp_path):
    destination = tmp_path / "results"
    assert external_directory(destination) == destination
    assert not destination.exists()
