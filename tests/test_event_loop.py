# tests/test_event_loop.py
import json

import pytest

import event_loop
import gohome
import validate
from store import Store


def test_process_next_event_returns_false_when_empty(tmp_path):
    store = Store(str(tmp_path / "state"))
    assert event_loop.process_next_event(store) is False


def test_process_next_event_calls_handler(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("wiki_updated", {"page": "test.md"})

    called = []
    original_handlers = event_loop.HANDLERS.copy()
    event_loop.HANDLERS["wiki_updated"] = lambda store, event: called.append(event["type"])
    try:
        assert event_loop.process_next_event(store) is True
        assert len(called) == 1
        event = store.get_event(1)
        assert event["status"] == "done"
    finally:
        event_loop.HANDLERS.clear()
        event_loop.HANDLERS.update(original_handlers)


def test_process_next_event_marks_failed_on_exception(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("wiki_updated", {"page": "test.md"})

    def failing_handler(store, event):
        raise RuntimeError("boom")

    original_handlers = event_loop.HANDLERS.copy()
    event_loop.HANDLERS["wiki_updated"] = failing_handler
    try:
        assert event_loop.process_next_event(store) is True
        event = store.get_event(1)
        assert event["status"] == "failed"
        assert "boom" in event["error"]
    finally:
        event_loop.HANDLERS.clear()
        event_loop.HANDLERS.update(original_handlers)


def test_process_next_event_unknown_type(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("totally_unknown_type", {})
    assert event_loop.process_next_event(store) is True
    event = store.get_event(1)
    assert event["status"] == "failed"
    assert "unknown" in event["error"]


def test_run_loop_drains_all_events(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("wiki_updated", {"page": "a.md"})
    store.insert_event("wiki_updated", {"page": "b.md"})
    store.insert_event("wiki_updated", {"page": "c.md"})

    count = []
    original_handlers = event_loop.HANDLERS.copy()
    event_loop.HANDLERS["wiki_updated"] = lambda store, event: count.append(1)
    try:
        event_loop.run_loop(store)
        assert len(count) == 3
        pending = store.get_events_by_status("pending")
        assert len(pending) == 0
    finally:
        event_loop.HANDLERS.clear()
        event_loop.HANDLERS.update(original_handlers)


def test_run_loop_processes_in_order(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("wiki_updated", {"order": 1})
    store.insert_event("wiki_updated", {"order": 2})

    order = []
    original_handlers = event_loop.HANDLERS.copy()
    event_loop.HANDLERS["wiki_updated"] = lambda store, event: order.append(
        json.loads(event["payload"])["order"]
    )
    try:
        event_loop.run_loop(store)
        assert order == [1, 2]
    finally:
        event_loop.HANDLERS.clear()
        event_loop.HANDLERS.update(original_handlers)


import sys


def _make_msg(store, msg_id="abc123", body_text="Hello from Alice"):
    store.insert_message({
        "msg_id": msg_id,
        "message_id": f"<{msg_id}@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Test email",
        "body_text": body_text,
        "body_hash": f"hash_{msg_id}",
    })


def test_handle_email_received_creates_triage_event(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    triage_output = json.dumps({"relevant": True, "confidence": 0.9, "reason": "important"})

    def fake_run_gohome(**kwargs):
        store.insert_audit_entry(kwargs["event_id"], kwargs["action"], kwargs.get("prompt", ""), kwargs.get("source"))
        return gohome.GoHomeResult(output=triage_output, exit_code=0, duration_ms=10)

    monkeypatch.setattr("gohome.run_gohome", fake_run_gohome)
    (tmp_path / "wiki").mkdir()
    monkeypatch.setattr("config.WIKI_PATH", str(tmp_path / "wiki"))
    guidelines = tmp_path / "wiki" / "EMAIL_APPROVAL_GUIDELINES.md"
    guidelines.write_text("# Guidelines\n")
    monkeypatch.setattr("config.GUIDELINES_PATH", str(guidelines))

    eid = store.insert_event("email_received", {"msg_id": "abc123"}, source="webhook")
    store.mark_event(eid, "processing")
    event = store.get_event(eid)
    event_loop.handle_email_received(store, event)

    events = store.get_events_by_status("pending")
    assert len(events) == 1
    assert events[0]["type"] == "triage_complete"
    payload = json.loads(events[0]["payload"])
    assert payload["relevant"] is True
    assert payload["confidence"] == 0.9


def test_handle_triage_complete_high_confidence(tmp_path):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    store.insert_event("email_received", {"msg_id": "abc123"})
    eid = store.insert_event(
        "triage_complete",
        {"msg_id": "abc123", "relevant": True, "confidence": 0.95, "reason": "important"},
        parent_id=1,
    )
    import config
    original = config.TRIAGE_CONFIDENCE_THRESHOLD
    config.TRIAGE_CONFIDENCE_THRESHOLD = 0.9
    try:
        event = store.get_event(eid)
        event_loop.handle_triage_complete(store, event)
        events = store.get_events_by_status("pending")
        assert any(e["type"] == "wiki_write" for e in events)
    finally:
        config.TRIAGE_CONFIDENCE_THRESHOLD = original


def test_handle_triage_complete_low_confidence_queues_review(tmp_path):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    store.insert_event("email_received", {"msg_id": "abc123"})
    eid = store.insert_event(
        "triage_complete",
        {"msg_id": "abc123", "relevant": True, "confidence": 0.4, "reason": "uncertain"},
        parent_id=1,
    )
    import config
    original = config.TRIAGE_CONFIDENCE_THRESHOLD
    config.TRIAGE_CONFIDENCE_THRESHOLD = 0.7
    try:
        event = store.get_event(eid)
        event_loop.handle_triage_complete(store, event)
        reviews = store.get_pending_reviews()
        assert len(reviews) == 1
        assert reviews[0]["stage"] == "triage"
    finally:
        config.TRIAGE_CONFIDENCE_THRESHOLD = original


def test_handle_triage_complete_not_relevant_done(tmp_path):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    eid = store.insert_event(
        "triage_complete",
        {"msg_id": "abc123", "relevant": False, "confidence": 0.95, "reason": "spam"},
    )
    store.mark_event(eid, "processing")
    event = store.get_event(eid)
    event_loop.handle_triage_complete(store, event)
    pending_events = store.get_events_by_status("pending")
    assert len(pending_events) == 0


def test_handle_triage_complete_low_confidence_rejection_queues_review(tmp_path):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    eid = store.insert_event(
        "triage_complete",
        {"msg_id": "abc123", "relevant": False, "confidence": 0.6, "reason": "maybe spam"},
    )
    store.mark_event(eid, "processing")
    import config
    original = config.TRIAGE_CONFIDENCE_THRESHOLD
    config.TRIAGE_CONFIDENCE_THRESHOLD = 0.9
    try:
        event = store.get_event(eid)
        event_loop.handle_triage_complete(store, event)
        reviews = store.get_pending_reviews()
        assert len(reviews) == 1
        assert reviews[0]["stage"] == "triage"
    finally:
        config.TRIAGE_CONFIDENCE_THRESHOLD = original


def test_handle_triage_complete_uses_state_threshold(tmp_path):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    store.set_state("triage_confidence_threshold", "0.95")

    eid = store.insert_event(
        "triage_complete",
        {"msg_id": "abc123", "relevant": True, "confidence": 0.92, "reason": "probably relevant"},
    )
    store.mark_event(eid, "processing")
    import config
    original = config.TRIAGE_CONFIDENCE_THRESHOLD
    config.TRIAGE_CONFIDENCE_THRESHOLD = 0.9
    try:
        event = store.get_event(eid)
        event_loop.handle_triage_complete(store, event)
        reviews = store.get_pending_reviews()
        assert len(reviews) == 1
    finally:
        config.TRIAGE_CONFIDENCE_THRESHOLD = original


def test_handle_wiki_upkeep_creates_reviews(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))

    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    (wiki_dir / "index.md").write_text("# Index\n")
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))

    issues = [
        {
            "type": "stale",
            "description": "Deadline has passed",
            "affected_pages": ["records/deadlines.md"],
        }
    ]
    (wiki_dir / "wiki_issues.json").write_text(json.dumps(issues))

    def fake_run_gohome(**kwargs):
        store.insert_audit_entry(kwargs["event_id"], kwargs["action"], kwargs.get("prompt", ""), kwargs.get("source"))
        return gohome.GoHomeResult(output="Fixed 2 duplicates", exit_code=0, duration_ms=10)

    monkeypatch.setattr("event_loop.build_upkeep_prompt", lambda: "fake prompt")
    monkeypatch.setattr("gohome.run_gohome", fake_run_gohome)

    eid = store.insert_event("wiki_upkeep", {}, source="scheduler")
    store.mark_event(eid, "processing")
    event = store.get_event(eid)
    event_loop.handle_wiki_upkeep(store, event)

    reviews = store.get_pending_reviews()
    assert len(reviews) == 1
    assert reviews[0]["stage"] == "upkeep"


def test_handle_review_decided_upkeep_approved(tmp_path):
    store = Store(str(tmp_path / "state"))

    eid = store.insert_event("wiki_upkeep", {}, source="scheduler")
    rid = store.insert_review(eid, "", "upkeep", {
        "type": "stale",
        "description": "Deadline passed",
        "affected_pages": ["records/deadlines.md"],
        "suggested_fix": "Remove expired entry for concert on 2026-01-15",
    })
    store.decide_review(rid, "approved", reviewer_note="yes remove it")

    review_event_id = store.insert_event("review_decided", {
        "review_id": rid,
        "action": "approved",
        "reviewer_note": "yes remove it",
    }, source="user")
    store.mark_event(review_event_id, "processing")
    event = store.get_event(review_event_id)
    event_loop.handle_review_decided(store, event)

    pending = store.get_events_by_status("pending")
    upkeep_fixes = [e for e in pending if e["type"] == "wiki_upkeep_fix"]
    assert len(upkeep_fixes) == 1
    payload = json.loads(upkeep_fixes[0]["payload"])
    assert payload["issue"]["type"] == "stale"
    assert payload["reviewer_note"] == "yes remove it"
    assert not any(e["type"] == "guidelines_update" for e in pending)


def test_handle_wiki_upkeep_no_issues(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))

    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))

    def fake_run_gohome(**kwargs):
        store.insert_audit_entry(kwargs["event_id"], kwargs["action"], kwargs.get("prompt", ""), kwargs.get("source"))
        return gohome.GoHomeResult(output="No issues found", exit_code=0, duration_ms=10)

    monkeypatch.setattr("event_loop.build_upkeep_prompt", lambda: "fake prompt")
    monkeypatch.setattr("gohome.run_gohome", fake_run_gohome)

    eid = store.insert_event("wiki_upkeep", {}, source="scheduler")
    store.mark_event(eid, "processing")
    event = store.get_event(eid)
    event_loop.handle_wiki_upkeep(store, event)

    reviews = store.get_pending_reviews()
    assert len(reviews) == 0


# --- OKF validation wiring -------------------------------------------------

_OKF_PAGE = (
    "---\n"
    "type: Record\n"
    "generated: {{ by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }}\n"
    "sources:\n"
    "  - id: src1\n"
    "    resource: '{resource}'\n"
    "---\n"
    "# Content\n"
)

_NO_FRONTMATTER = "# A page GoHome forgot to give frontmatter\n"


def _stub_gohome(tmp_path, monkeypatch, store, writer):
    """Point config.WIKI_PATH at a temp wiki; GoHome just runs `writer`."""
    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir(exist_ok=True)
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))

    def fake_run_gohome(**kwargs):
        store.insert_audit_entry(
            kwargs["event_id"], kwargs["action"],
            kwargs.get("prompt", ""), kwargs.get("source"),
        )
        writer(wiki_dir)
        return gohome.GoHomeResult(output="wrote pages", exit_code=0, duration_ms=10)

    monkeypatch.setattr("gohome.run_gohome", fake_run_gohome)
    return wiki_dir


def _write_page(wiki_dir, name, resource="email:2026-07-01/abc123"):
    (wiki_dir / name).write_text(_OKF_PAGE.format(resource=resource))


def _start_wiki_write(store):
    _make_msg(store)
    eid = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    store.mark_event(eid, "processing")
    return store.get_event(eid)


def _start_upkeep_fix(store):
    eid = store.insert_event(
        "wiki_upkeep_fix",
        {
            "issue": {
                "type": "duplicate",
                "description": "Two pages describe the same booking",
                "affected_pages": ["a.md", "b.md"],
                "suggested_fix": "Merge them",
            },
            "reviewer_note": "merge please",
        },
        source="user",
    )
    store.mark_event(eid, "processing")
    return store.get_event(eid)


def _pending_types(store):
    return [e["type"] for e in store.get_events_by_status("pending")]


def test_handle_wiki_write_valid_page_emits_wiki_updated(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_gohome(tmp_path, monkeypatch, store,
                 lambda w: _write_page(w, "record.md"))

    event_loop.handle_wiki_write(store, _start_wiki_write(store))

    assert _pending_types(store) == ["wiki_updated"]


def test_handle_wiki_write_invalid_page_raises(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_gohome(tmp_path, monkeypatch, store,
                 lambda w: (w / "record.md").write_text(_NO_FRONTMATTER))

    with pytest.raises(RuntimeError) as exc:
        event_loop.handle_wiki_write(store, _start_wiki_write(store))

    assert "OKF validation failed" in str(exc.value)
    assert "record.md" in str(exc.value)
    assert _pending_types(store) == []


def test_handle_wiki_write_no_files_written_succeeds(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_gohome(tmp_path, monkeypatch, store, lambda w: None)

    event_loop.handle_wiki_write(store, _start_wiki_write(store))

    assert _pending_types(store) == ["wiki_updated"]


def test_handle_wiki_write_duplicate_source_raises(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    wiki_dir = _stub_gohome(tmp_path, monkeypatch, store,
                            lambda w: _write_page(w, "b.md"))
    _write_page(wiki_dir, "a.md")  # already on disk, same source

    with pytest.raises(RuntimeError) as exc:
        event_loop.handle_wiki_write(store, _start_wiki_write(store))

    assert "Duplicate source" in str(exc.value)
    assert _pending_types(store) == []


def test_handle_wiki_upkeep_fix_valid_page_emits_wiki_updated(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_gohome(tmp_path, monkeypatch, store,
                 lambda w: _write_page(w, "record.md"))

    event_loop.handle_wiki_upkeep_fix(store, _start_upkeep_fix(store))

    assert _pending_types(store) == ["wiki_updated"]


def test_handle_wiki_upkeep_fix_invalid_page_raises(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_gohome(tmp_path, monkeypatch, store,
                 lambda w: (w / "record.md").write_text(_NO_FRONTMATTER))

    with pytest.raises(RuntimeError) as exc:
        event_loop.handle_wiki_upkeep_fix(store, _start_upkeep_fix(store))

    assert "OKF validation failed" in str(exc.value)
    assert _pending_types(store) == []


def test_handle_wiki_upkeep_fix_no_files_written_succeeds(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_gohome(tmp_path, monkeypatch, store, lambda w: None)

    event_loop.handle_wiki_upkeep_fix(store, _start_upkeep_fix(store))

    assert _pending_types(store) == ["wiki_updated"]


def test_handle_wiki_upkeep_fix_allows_duplicate_source(tmp_path, monkeypatch):
    """Consolidating pages legitimately makes them share sources."""
    store = Store(str(tmp_path / "state"))
    wiki_dir = _stub_gohome(tmp_path, monkeypatch, store,
                            lambda w: _write_page(w, "b.md"))
    _write_page(wiki_dir, "a.md")  # already on disk, same source

    event_loop.handle_wiki_upkeep_fix(store, _start_upkeep_fix(store))

    assert _pending_types(store) == ["wiki_updated"]


# --- Validation survives retries -------------------------------------------


def _attempt_writer(*writers):
    """A GoHome stub body that does something different on each attempt."""
    calls = []

    def writer(wiki_dir):
        i = len(calls)
        calls.append(1)
        if i < len(writers) and writers[i] is not None:
            writers[i](wiki_dir)

    writer.calls = calls
    return writer


def _snapshot_key(event_id):
    return f"okf_snapshot_{event_id}"


def test_wiki_write_retry_revalidates_page_from_failed_attempt(tmp_path, monkeypatch):
    """A bad page must not be laundered in by a retry that writes nothing."""
    store = Store(str(tmp_path / "state"))
    _make_msg(store)
    writer = _attempt_writer(
        lambda w: (w / "record.md").write_text(_NO_FRONTMATTER),
        None,  # retry touches nothing; the bad page is still on disk
    )
    _stub_gohome(tmp_path, monkeypatch, store, writer)

    eid = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")

    assert event_loop.process_next_event(store) is True
    first = store.get_event(eid)
    assert first["status"] == "failed"
    assert "OKF validation failed" in first["error"]
    # The pre-attempt snapshot is kept so the retry can reuse it.
    assert store.get_state(_snapshot_key(eid)) is not None

    store.reset_event(eid)
    assert event_loop.process_next_event(store) is True
    second = store.get_event(eid)
    assert second["status"] == "failed"
    assert "OKF validation failed" in second["error"]
    assert "record.md" in second["error"]
    assert _pending_types(store) == []
    assert len(writer.calls) == 2


def test_wiki_write_retry_succeeds_and_clears_snapshot(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)
    writer = _attempt_writer(
        lambda w: (w / "record.md").write_text(_NO_FRONTMATTER),
        lambda w: _write_page(w, "record.md"),  # retry fixes the page
    )
    _stub_gohome(tmp_path, monkeypatch, store, writer)

    eid = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    assert event_loop.process_next_event(store) is True
    assert store.get_event(eid)["status"] == "failed"

    store.reset_event(eid)
    assert event_loop.process_next_event(store) is True
    assert store.get_event(eid)["status"] == "done"
    assert _pending_types(store) == ["wiki_updated"]
    assert store.get_state(_snapshot_key(eid)) is None


def test_wiki_write_success_leaves_no_snapshot_behind(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)
    _stub_gohome(tmp_path, monkeypatch, store,
                 lambda w: _write_page(w, "record.md"))

    eid = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    assert event_loop.process_next_event(store) is True

    assert store.get_event(eid)["status"] == "done"
    assert store.get_state(_snapshot_key(eid)) is None


def test_upkeep_fix_retry_revalidates_page_from_failed_attempt(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    writer = _attempt_writer(
        lambda w: (w / "record.md").write_text(_NO_FRONTMATTER),
        None,
    )
    _stub_gohome(tmp_path, monkeypatch, store, writer)

    event = _start_upkeep_fix(store)
    store.reset_event(event["id"])

    assert event_loop.process_next_event(store) is True
    assert store.get_event(event["id"])["status"] == "failed"

    store.reset_event(event["id"])
    assert event_loop.process_next_event(store) is True
    second = store.get_event(event["id"])
    assert second["status"] == "failed"
    assert "OKF validation failed" in second["error"]
    assert _pending_types(store) == []


def test_upkeep_fix_retry_succeeds_and_clears_snapshot(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    writer = _attempt_writer(
        lambda w: (w / "record.md").write_text(_NO_FRONTMATTER),
        lambda w: _write_page(w, "record.md"),
    )
    _stub_gohome(tmp_path, monkeypatch, store, writer)

    event = _start_upkeep_fix(store)
    eid = event["id"]
    store.reset_event(eid)

    assert event_loop.process_next_event(store) is True
    assert store.get_event(eid)["status"] == "failed"

    store.reset_event(eid)
    assert event_loop.process_next_event(store) is True
    assert store.get_event(eid)["status"] == "done"
    assert _pending_types(store) == ["wiki_updated"]
    assert store.get_state(_snapshot_key(eid)) is None


def test_snapshot_is_per_event(tmp_path, monkeypatch):
    """Two events in flight must not share one snapshot key."""
    store = Store(str(tmp_path / "state"))
    _make_msg(store)
    writer = _attempt_writer(
        lambda w: (w / "one.md").write_text(_NO_FRONTMATTER),
        lambda w: (w / "two.md").write_text(_NO_FRONTMATTER),
    )
    _stub_gohome(tmp_path, monkeypatch, store, writer)

    first = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    second = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")

    assert event_loop.process_next_event(store) is True
    assert event_loop.process_next_event(store) is True

    assert store.get_state(_snapshot_key(first)) is not None
    assert store.get_state(_snapshot_key(second)) is not None
    assert store.get_state(_snapshot_key(first)) != store.get_state(_snapshot_key(second))


def test_corrupt_persisted_snapshot_falls_back(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _make_msg(store)
    _stub_gohome(tmp_path, monkeypatch, store,
                 lambda w: _write_page(w, "record.md"))

    eid = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    store.set_state(_snapshot_key(eid), "not json at all")

    assert event_loop.process_next_event(store) is True
    assert store.get_event(eid)["status"] == "done"


# --- OKF one-shot migration ------------------------------------------------


def _stub_migrate_gohome(tmp_path, monkeypatch, store, *,
                         exit_code=0, output="Migrated 5 pages", writer=None):
    """Point config.WIKI_PATH at a temp wiki and record the GoHome kwargs."""
    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir(exist_ok=True)
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))
    calls = []

    def fake_run_gohome(**kwargs):
        calls.append(kwargs)
        store.insert_audit_entry(
            kwargs["event_id"], kwargs["action"],
            kwargs.get("prompt", ""), kwargs.get("source"),
        )
        if writer is not None:
            writer(wiki_dir)
        return gohome.GoHomeResult(output=output, exit_code=exit_code, duration_ms=100)

    monkeypatch.setattr("gohome.run_gohome", fake_run_gohome)
    return wiki_dir, calls


def _start_migrate(store, payload=None, source="manual"):
    eid = store.insert_event("wiki_migrate", payload or {}, source=source)
    store.mark_event(eid, "processing")
    return store.get_event(eid)


def _updated_payload(store):
    updated = [e for e in store.get_events_by_status("pending") if e["type"] == "wiki_updated"]
    assert len(updated) == 1
    return json.loads(updated[0]["payload"])


def test_handle_wiki_migrate(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    wiki_dir, calls = _stub_migrate_gohome(tmp_path, monkeypatch, store)

    event_loop.handle_wiki_migrate(store, _start_migrate(store, source="manual"))

    assert _pending_types(store) == ["wiki_updated"]
    assert len(calls) == 1
    kwargs = calls[0]
    assert kwargs["action"] == "migrate"
    # Without work_dir GoHome inherits the process CWD and migrates the wrong tree.
    assert kwargs["work_dir"] == str(wiki_dir)
    assert kwargs["source"] == "manual"
    # Pin the template: upkeep.txt contains neither of these.
    assert "OKF v0.2" in kwargs["prompt"]
    assert "wiki migration agent" in kwargs["prompt"]


def test_handle_wiki_migrate_gohome_failure_raises(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_migrate_gohome(tmp_path, monkeypatch, store,
                         exit_code=1, output="migration blew up")

    with pytest.raises(RuntimeError) as exc:
        event_loop.handle_wiki_migrate(store, _start_migrate(store))

    assert "migration blew up" in str(exc.value)
    assert _pending_types(store) == []
    assert store.get_state("okf_migrated_at") is None


# --- Migration reports conformance without enforcing it --------------------


def test_handle_wiki_migrate_clean_wiki_reports_no_errors(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _stub_migrate_gohome(tmp_path, monkeypatch, store,
                         writer=lambda w: _write_page(w, "record.md"))

    event_loop.handle_wiki_migrate(store, _start_migrate(store))

    payload = _updated_payload(store)
    assert payload["migrate"] is True
    assert payload["validation_errors"] == []
    assert payload["validation_error_count"] == 0


def test_handle_wiki_migrate_records_leftover_nonconformant_pages(tmp_path, monkeypatch):
    """A page the migration failed to convert is reported, not raised."""
    store = Store(str(tmp_path / "state"))

    def writer(w):
        _write_page(w, "record.md")
        (w / "legacy_a.md").write_text(_NO_FRONTMATTER)

    _stub_migrate_gohome(tmp_path, monkeypatch, store, writer=writer)

    event_loop.handle_wiki_migrate(store, _start_migrate(store))

    payload = _updated_payload(store)
    assert payload["validation_error_count"] == 1
    assert any("legacy_a.md" in e for e in payload["validation_errors"])
    # Non-fatal: the migration still completed and stamped itself.
    assert store.get_state("okf_migrated_at") is not None


def test_handle_wiki_migrate_caps_reported_errors(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    n = validate.MAX_REPORTED_ERRORS + 3

    def writer(w):
        for i in range(n):
            (w / f"legacy_{i}.md").write_text(_NO_FRONTMATTER)

    _stub_migrate_gohome(tmp_path, monkeypatch, store, writer=writer)

    event_loop.handle_wiki_migrate(store, _start_migrate(store))

    payload = _updated_payload(store)
    assert payload["validation_error_count"] == n
    assert len(payload["validation_errors"]) == validate.MAX_REPORTED_ERRORS


# --- Migration is one-shot -------------------------------------------------


def test_handle_wiki_migrate_second_run_is_a_noop(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _, calls = _stub_migrate_gohome(tmp_path, monkeypatch, store)

    event_loop.handle_wiki_migrate(store, _start_migrate(store))
    stamp = store.get_state("okf_migrated_at")
    assert len(calls) == 1

    event_loop.handle_wiki_migrate(store, _start_migrate(store))

    # The destructive prompt did not run a second time.
    assert len(calls) == 1
    assert store.get_state("okf_migrated_at") == stamp
    assert _pending_types(store) == ["wiki_updated"]


def test_handle_wiki_migrate_force_reruns(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))
    _, calls = _stub_migrate_gohome(tmp_path, monkeypatch, store)

    event_loop.handle_wiki_migrate(store, _start_migrate(store))
    event_loop.handle_wiki_migrate(store, _start_migrate(store, {"force": True}))

    assert len(calls) == 2
    assert _pending_types(store) == ["wiki_updated", "wiki_updated"]


# --- Migration invalidates persisted retry snapshots ------------------------


def test_migrate_clears_snapshots_so_failed_wiki_write_can_retry(tmp_path, monkeypatch):
    """A snapshot older than the migration would deadlock its event forever."""
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))
    (wiki_dir / "old.md").write_text(_NO_FRONTMATTER)

    # Attempt 1 of wiki_write fails, persisting a snapshot of the pre-OKF wiki.
    def bad_write(**kwargs):
        (wiki_dir / "record.md").write_text(_NO_FRONTMATTER)
        return gohome.GoHomeResult(output="wrote", exit_code=0, duration_ms=10)

    monkeypatch.setattr("gohome.run_gohome", bad_write)
    write_id = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    assert event_loop.process_next_event(store) is True
    assert store.get_event(write_id)["status"] == "failed"
    assert store.get_state(_snapshot_key(write_id)) is not None

    # The migration rewrites old.md but leaves it non-conformant.
    def migrate_run(**kwargs):
        (wiki_dir / "old.md").write_text(_NO_FRONTMATTER + "touched by migration\n")
        return gohome.GoHomeResult(output="migrated", exit_code=0, duration_ms=10)

    monkeypatch.setattr("gohome.run_gohome", migrate_run)
    event_loop.handle_wiki_migrate(store, _start_migrate(store))

    assert store.get_state(_snapshot_key(write_id)) is None

    # Retry: GoHome writes a valid page, and only that page is in scope.
    def good_write(**kwargs):
        _write_page(wiki_dir, "record.md")
        return gohome.GoHomeResult(output="wrote", exit_code=0, duration_ms=10)

    monkeypatch.setattr("gohome.run_gohome", good_write)
    store.reset_event(write_id)
    event_loop.run_loop(store)  # drains the migration's wiki_updated first
    assert store.get_event(write_id)["error"] is None
    assert store.get_event(write_id)["status"] == "done"


# --- Non-page markdown is out of scope for OKF validation -------------------


def test_guidelines_rewrite_does_not_strand_a_failed_wiki_write(tmp_path, monkeypatch):
    """The exact reproduced deadlock: a file that never carries frontmatter
    lands inside WIKI_PATH between a failed wiki_write and its retry."""
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    wiki_dir = tmp_path / "wiki"
    (wiki_dir / "wiki").mkdir(parents=True)
    guidelines = wiki_dir / "EMAIL_APPROVAL_GUIDELINES.md"
    guidelines.write_text("# Guidelines\n\nApprove invoices.\n")
    (wiki_dir / "SCHEMA.md").write_text("# Schema\n\nOKF v0.2.\n")
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))
    monkeypatch.setattr("config.GUIDELINES_PATH", str(guidelines))

    # 1. wiki_write hits a transient GoHome failure; the snapshot is persisted.
    monkeypatch.setattr(
        "gohome.run_gohome",
        lambda **kw: gohome.GoHomeResult(output="transient", exit_code=1, duration_ms=1),
    )
    write_id = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    assert event_loop.process_next_event(store) is True
    assert store.get_event(write_id)["status"] == "failed"
    assert store.get_state(_snapshot_key(write_id)) is not None

    # 2. A review decision rewrites the guidelines file inside WIKI_PATH.
    def rewrite_guidelines(**kw):
        guidelines.write_text("# Guidelines\n\nApprove invoices and receipts.\n")
        return gohome.GoHomeResult(output="updated", exit_code=0, duration_ms=1)

    monkeypatch.setattr("gohome.run_gohome", rewrite_guidelines)
    gid = store.insert_event("guidelines_update", {
        "action": "approved", "stage": "triage", "sender": "a@example.com",
        "subject": "s", "reviewer_note": "", "content": {},
    }, source="user")
    store.mark_event(gid, "processing")
    event_loop.handle_guidelines_update(store, store.get_event(gid))

    # 3. The operator retries the wiki_write. GoHome writes a conformant page.
    monkeypatch.setattr(
        "gohome.run_gohome",
        lambda **kw: (_write_page(wiki_dir / "wiki", "page.md"),
                      gohome.GoHomeResult(output="wrote", exit_code=0, duration_ms=1))[1],
    )
    store.reset_event(write_id)
    event_loop.run_loop(store)

    assert store.get_event(write_id)["error"] is None
    assert store.get_event(write_id)["status"] == "done"


def test_non_conformant_page_under_wiki_still_fails(tmp_path, monkeypatch):
    """Excluding non-page markdown must not blunt the check on real pages."""
    store = Store(str(tmp_path / "state"))
    _make_msg(store)

    wiki_dir = tmp_path / "wiki"
    (wiki_dir / "wiki").mkdir(parents=True)
    (wiki_dir / "SCHEMA.md").write_text("# Schema\n")
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))
    monkeypatch.setattr("config.GUIDELINES_PATH", str(wiki_dir / "EMAIL_APPROVAL_GUIDELINES.md"))
    monkeypatch.setattr(
        "gohome.run_gohome",
        lambda **kw: ((wiki_dir / "wiki" / "page.md").write_text(_NO_FRONTMATTER),
                      gohome.GoHomeResult(output="wrote", exit_code=0, duration_ms=1))[1],
    )

    eid = store.insert_event("wiki_write", {"msg_id": "abc123"}, source="webhook")
    store.mark_event(eid, "processing")
    with pytest.raises(RuntimeError) as exc:
        event_loop.handle_wiki_write(store, store.get_event(eid))

    assert "page.md" in str(exc.value)


def test_migrate_report_ignores_non_page_markdown(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))

    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    guidelines = wiki_dir / "EMAIL_APPROVAL_GUIDELINES.md"
    guidelines.write_text("# Guidelines\n")
    (wiki_dir / "SCHEMA.md").write_text("# Schema\n")
    monkeypatch.setattr("config.GUIDELINES_PATH", str(guidelines))
    _stub_migrate_gohome(tmp_path, monkeypatch, store,
                         writer=lambda w: _write_page(w, "record.md"))

    event_loop.handle_wiki_migrate(store, _start_migrate(store))

    payload = _updated_payload(store)
    assert payload["validation_errors"] == []
    assert payload["validation_error_count"] == 0


def test_migrate_guard_is_stamped_before_post_migration_work(tmp_path, monkeypatch):
    """GoHome has already rewritten the wiki, so a later failure must not
    leave the event retryable into a second destructive pass."""
    store = Store(str(tmp_path / "state"))
    _stub_migrate_gohome(tmp_path, monkeypatch, store)
    monkeypatch.setattr(
        "validate.validate_wiki_dir",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("scan blew up")),
    )

    with pytest.raises(OSError):
        event_loop.handle_wiki_migrate(store, _start_migrate(store))

    assert store.get_state(event_loop.MIGRATED_AT_KEY) is not None


def test_guidelines_rewrite_does_not_strand_a_failed_upkeep_fix(tmp_path, monkeypatch):
    """wiki_upkeep_fix persists snapshots too, so it deadlocks the same way."""
    store = Store(str(tmp_path / "state"))

    wiki_dir = tmp_path / "wiki"
    (wiki_dir / "wiki").mkdir(parents=True)
    guidelines = wiki_dir / "EMAIL_APPROVAL_GUIDELINES.md"
    guidelines.write_text("# Guidelines\n")
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))
    monkeypatch.setattr("config.GUIDELINES_PATH", str(guidelines))

    monkeypatch.setattr(
        "gohome.run_gohome",
        lambda **kw: gohome.GoHomeResult(output="transient", exit_code=1, duration_ms=1),
    )
    fix_id = _start_upkeep_fix(store)["id"]
    with pytest.raises(RuntimeError):
        event_loop.handle_wiki_upkeep_fix(store, store.get_event(fix_id))
    assert store.get_state(_snapshot_key(fix_id)) is not None

    guidelines.write_text("# Guidelines\n\nRewritten by a review decision.\n")

    monkeypatch.setattr(
        "gohome.run_gohome",
        lambda **kw: (_write_page(wiki_dir / "wiki", "merged.md"),
                      gohome.GoHomeResult(output="fixed", exit_code=0, duration_ms=1))[1],
    )
    event_loop.handle_wiki_upkeep_fix(store, store.get_event(fix_id))

    assert "wiki_updated" in _pending_types(store)
