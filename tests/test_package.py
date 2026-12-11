"""A handoff must include runnable resources and exclude machine-specific data."""

import hashlib
import json
from zipfile import ZipFile

import pytest

from scripts import package_app


@pytest.mark.parametrize('missing', ['README.md', 'data/products.json', 'assets/portal.css', '.github/workflows/checks.yml'])
def test_missing_required_resource_blocks_export(tmp_path, monkeypatch, missing):
    monkeypatch.setattr(package_app, 'ROOT', tmp_path / 'source')
    for name in package_app.REQUIRED_FILES:
        path = package_app.ROOT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('placeholder', encoding='utf-8')
    (package_app.ROOT / missing).unlink()
    with pytest.raises(FileNotFoundError, match='Required application file'):
        package_app.source_files()


def test_export_includes_resources_with_matching_hashes_and_portable_paths(tmp_path):
    assert package_app.main(tmp_path / 'packages') == 0
    with ZipFile(tmp_path / 'packages' / 'RepairDesk-App.zip') as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read('RepairDesk/source-manifest.json'))
        names = {item['path'] for item in manifest['files']}
        assert set(package_app.REQUIRED_FILES) <= names
        assert any(name.startswith('tests/') for name in names)
        assert not any('\\' in name for name in archive.namelist())
        forbidden = {'.venv', '.git', '.local-data', '.local-run', 'docs', 'evidence', 'submission'}
        assert not any(forbidden.intersection(name.split('/')) for name in names)
        for item in manifest['files']:
            data = archive.read('RepairDesk/' + item['path'])
            assert hashlib.sha256(data).hexdigest() == item['sha256']
