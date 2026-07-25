# tests/test_cli.py
import cli
import gohome
from store import Store


def _setup(tmp_path, monkeypatch):
    """Point the CLI at a throwaway state dir and wiki, with GoHome stubbed."""
    import config

    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    monkeypatch.setattr(config, "STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(config, "WIKI_PATH", str(wiki_dir))
    monkeypatch.setattr(config, "GUIDELINES_PATH", str(wiki_dir / "EMAIL_APPROVAL_GUIDELINES.md"))
    monkeypatch.setattr(
        gohome, "run_gohome",
        lambda **kw: gohome.GoHomeResult(output="migrated", exit_code=0, duration_ms=1),
    )
    return wiki_dir


def test_cmd_migrate_reports_conformance_despite_a_backlog(tmp_path, monkeypatch, capsys):
    """run_loop drains every event, so the migration's child can end up far
    outside any recent-events window. The report must survive that.

    wiki_migrate outranks email_received, so the migration and its child are
    created FIRST and the drained backlog then buries them under its own
    downstream events.
    """
    import config
    wiki_dir = _setup(tmp_path, monkeypatch)
    (wiki_dir / "legacy.md").write_text("# No frontmatter\n")
    monkeypatch.setattr(
        gohome, "run_gohome",
        lambda **kw: gohome.GoHomeResult(
            output='{"relevant": true, "confidence": 1.0}', exit_code=0, duration_ms=1,
        ),
    )

    store = Store(config.STATE_DIR)
    for i in range(25):
        store.insert_message({
            "msg_id": f"m{i}", "message_id": f"<m{i}@example.com>",
            "date": "2026-07-01T10:00:00Z", "sender": "a@example.com",
            "subject": "s", "body_text": "b", "body_hash": f"h{i}",
        })
        store.insert_event("email_received", {"msg_id": f"m{i}"}, source="batch")

    cli.cmd_migrate(yes=True)

    # The backlog really did bury the child beyond a 50-event window.
    parent = [e for e in store.get_all_events(limit=500) if e["type"] == "wiki_migrate"][0]
    child = store.get_events_by_parent(parent["id"])[0]
    assert child["id"] not in [e["id"] for e in store.get_all_events(limit=50)]

    out = capsys.readouterr().out
    assert "nothing to migrate" not in out
    assert "1 page(s) are not OKF-conformant" in out
    assert "legacy.md" in out


def test_cmd_migrate_aborts_without_confirmation(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr("builtins.input", lambda prompt="": "no")

    cli.cmd_migrate()

    out = capsys.readouterr().out
    assert "Aborted." in out
    import config
    assert Store(config.STATE_DIR).get_state("okf_migrated_at") is None


def test_cmd_migrate_is_one_shot(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)

    cli.cmd_migrate(yes=True)
    capsys.readouterr()
    cli.cmd_migrate(yes=True)

    assert "already migrated" in capsys.readouterr().out
