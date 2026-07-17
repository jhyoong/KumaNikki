# tests/test_gohome.py
import subprocess
import gohome
from store import Store


def test_gohome_result_fields():
    result = gohome.GoHomeResult(output="hello", exit_code=0, duration_ms=100)
    assert result.output == "hello"
    assert result.exit_code == 0
    assert result.duration_ms == 100


def _fake_subprocess_run(stdout="", stderr="", returncode=0):
    def fake(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)
    return fake


def test_run_gohome_success(tmp_path, monkeypatch):
    monkeypatch.setattr("subprocess.run", _fake_subprocess_run(stdout='{"relevant": true}'))
    store = Store(str(tmp_path / "state"))
    event_id = store.insert_event("email_received", {"msg_id": "abc123"}, source="test")

    result = gohome.run_gohome(
        store=store,
        event_id=event_id,
        action="triage",
        prompt="test prompt",
        source="test",
    )
    assert result.exit_code == 0
    assert "relevant" in result.output

    entries = store.get_audit_entries(action="triage")
    assert len(entries) == 1
    assert entries[0]["output"] is not None
    assert entries[0]["duration_ms"] is not None


def test_run_gohome_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("subprocess.run", _fake_subprocess_run(stderr="error", returncode=1))
    store = Store(str(tmp_path / "state"))
    event_id = store.insert_event("email_received", {"msg_id": "abc123"})

    result = gohome.run_gohome(
        store=store,
        event_id=event_id,
        action="triage",
        prompt="test prompt",
        source="test",
    )
    assert result.exit_code == 1

    entries = store.get_audit_entries(action="triage")
    assert len(entries) == 1


def test_run_gohome_with_work_dir(tmp_path, monkeypatch):
    work_dir = str(tmp_path / "wiki")
    (tmp_path / "wiki").mkdir()

    def fake(cmd, **kwargs):
        assert kwargs.get("cwd") == work_dir
        return subprocess.CompletedProcess(cmd, 0, stdout=work_dir, stderr="")
    monkeypatch.setattr("subprocess.run", fake)

    store = Store(str(tmp_path / "state"))
    event_id = store.insert_event("email_received", {"msg_id": "abc123"})

    result = gohome.run_gohome(
        store=store,
        event_id=event_id,
        action="wiki_write",
        prompt="test prompt",
        source="test",
        work_dir=work_dir,
    )
    assert result.exit_code == 0
    assert work_dir in result.output
