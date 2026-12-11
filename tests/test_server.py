"""Process ownership and cross-platform launch safeguards."""

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import psutil
import pytest

from scripts import local_server as server


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'STATE', tmp_path / 'server.json')
    return server.STATE


def matching_process(monkeypatch):
    process = Mock(pid=12345)
    process.cmdline.return_value = [
        sys.executable, '-m', 'streamlit', 'run', str(server.ROOT / 'app.py'),
        '--server.address=127.0.0.1', '--server.port=8501',
    ]
    process.create_time.return_value = 100.0
    monkeypatch.setattr(server.psutil, 'Process', lambda pid: process)
    return process


@pytest.mark.parametrize('content', ['', '[]', '{}', '{"pid":-1}', '{"pid":true}', '{"pid":"123"}'])
def test_corrupt_state_cannot_select_a_process(state, monkeypatch, content):
    state.write_text(content, encoding='utf-8')
    lookup = Mock(side_effect=AssertionError('Invalid PID must not be inspected'))
    monkeypatch.setattr(server.psutil, 'Process', lookup)
    assert server.recorded_process() is None
    lookup.assert_not_called()


@pytest.mark.parametrize('created_time', [None, 100.0])
def test_matching_current_or_legacy_state_is_recognized(state, monkeypatch, created_time):
    process = matching_process(monkeypatch)
    record = {'pid': process.pid}
    if created_time is not None:
        record['created_time'] = created_time
    state.write_text(json.dumps(record), encoding='utf-8')
    assert server.recorded_process() is process


def test_reused_pid_is_not_stopped(state, monkeypatch):
    process = matching_process(monkeypatch)
    state.write_text(json.dumps({'pid': process.pid, 'created_time': 50.0}), encoding='utf-8')
    assert server.main('stop') == 0
    process.terminate.assert_not_called()
    process.kill.assert_not_called()


@pytest.mark.parametrize('argument', ['app', 'port', 'address'])
def test_another_project_or_listener_is_not_selected(state, monkeypatch, argument):
    process = matching_process(monkeypatch)
    command = process.cmdline.return_value
    if argument == 'app':
        command[4] = str(server.ROOT.parent / 'Another Project' / 'app.py')
    elif argument == 'port':
        command[-1] = '--server.port=8502'
    else:
        command[-2] = '--server.address=0.0.0.0'
    state.write_text(json.dumps({'pid': process.pid}), encoding='utf-8')
    assert server.recorded_process() is None


def test_real_unrelated_process_is_never_terminated(state):
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    try:
        state.write_text(json.dumps({'pid': child.pid}), encoding='utf-8')
        assert server.main('stop') == 0
        assert child.poll() is None
    finally:
        child.terminate()
        child.wait(timeout=10)


def test_shutdown_waits_then_kills_only_when_needed():
    process = Mock()
    process.wait.side_effect = [psutil.TimeoutExpired(5), 0]
    server.stop_process(process)
    process.terminate.assert_called_once()
    process.kill.assert_called_once()
    assert process.wait.call_count == 2


def test_successful_shutdown_does_not_kill():
    process = Mock()
    server.stop_process(process)
    process.terminate.assert_called_once()
    process.wait.assert_called_once_with(timeout=5)
    process.kill.assert_not_called()


def test_windows_detaches_without_posix_session_flag(monkeypatch):
    monkeypatch.setattr(server, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(subprocess, 'DETACHED_PROCESS', 8, raising=False)
    monkeypatch.setattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 512, raising=False)
    assert server.launch_options() == {'creationflags': 520}


def test_posix_launch_uses_a_new_session(monkeypatch):
    monkeypatch.setattr(server, 'sys', SimpleNamespace(platform='linux'))
    assert server.launch_options() == {'start_new_session': True}
