# tests/test_store.py
import json

from store import Store


def test_store_init_creates_db(tmp_path):
    store = Store(str(tmp_path / "state"))
    assert (tmp_path / "state" / "kumanikki.db").exists()


def test_state_get_set(tmp_path):
    store = Store(str(tmp_path / "state"))
    assert store.get_state("jmap_state") is None
    store.set_state("jmap_state", "token123")
    assert store.get_state("jmap_state") == "token123"
    store.set_state("jmap_state", "token456")
    assert store.get_state("jmap_state") == "token456"


def test_state_delete(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.set_state("okf_snapshot_1", "{}")
    store.delete_state("okf_snapshot_1")
    assert store.get_state("okf_snapshot_1") is None


def test_state_delete_missing_key_is_noop(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.delete_state("never_set")
    assert store.get_state("never_set") is None


def test_insert_message(tmp_path):
    store = Store(str(tmp_path / "state"))
    result = store.insert_message({
        "msg_id": "abc123",
        "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Hello",
        "body_text": "Hello world",
        "body_hash": "deadbeef",
    })
    assert result is True


def test_insert_duplicate_msg_id_returns_false(tmp_path):
    store = Store(str(tmp_path / "state"))
    msg = {
        "msg_id": "abc123",
        "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Hello",
        "body_text": "Hello world",
        "body_hash": "deadbeef",
    }
    store.insert_message(msg)
    assert store.insert_message(msg) is False


def test_msg_exists(tmp_path):
    store = Store(str(tmp_path / "state"))
    assert store.msg_exists("abc123") is False
    store.insert_message({
        "msg_id": "abc123",
        "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Hello",
        "body_text": "",
        "body_hash": "deadbeef",
    })
    assert store.msg_exists("abc123") is True


def test_hash_exists(tmp_path):
    store = Store(str(tmp_path / "state"))
    assert store.hash_exists("deadbeef") is False
    store.insert_message({
        "msg_id": "abc123",
        "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Hello",
        "body_text": "",
        "body_hash": "deadbeef",
    })
    assert store.hash_exists("deadbeef") is True


def test_get_message(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "abc123",
        "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Hello",
        "body_text": "Body here",
        "body_hash": "deadbeef",
    })
    msg = store.get_message("abc123")
    assert msg is not None
    assert msg["sender"] == "alice@example.com"
    assert msg["body_text"] == "Body here"
    assert store.get_message("nonexistent") is None


def test_insert_event(tmp_path):
    store = Store(str(tmp_path / "state"))
    event_id = store.insert_event("email_received", {"msg_id": "abc123"}, source="webhook")
    assert event_id == 1


def test_insert_event_with_parent(tmp_path):
    store = Store(str(tmp_path / "state"))
    parent_id = store.insert_event("email_received", {"msg_id": "abc123"}, source="webhook")
    child_id = store.insert_event("triage_complete", {"relevant": True}, parent_id=parent_id)
    event = store.get_event(child_id)
    assert event["parent_id"] == parent_id


def test_get_event(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"}, source="test")
    event = store.get_event(eid)
    assert event["type"] == "email_received"
    assert event["status"] == "pending"
    assert event["payload"] == json.dumps({"msg_id": "abc123"})
    assert store.get_event(999) is None


def test_next_pending_event(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("email_received", {"msg_id": "abc123"}, source="webhook")
    store.insert_event("email_received", {"msg_id": "def456"}, source="batch")
    event = store.next_pending_event()
    assert event is not None
    payload = json.loads(event["payload"])
    assert payload["msg_id"] == "abc123"


def test_next_pending_event_returns_none_when_empty(tmp_path):
    store = Store(str(tmp_path / "state"))
    assert store.next_pending_event() is None


def test_mark_event_processing(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"})
    store.mark_event(eid, "processing")
    event = store.get_event(eid)
    assert event["status"] == "processing"


def test_mark_event_done(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"})
    store.mark_event(eid, "done")
    event = store.get_event(eid)
    assert event["status"] == "done"
    assert event["processed_at"] is not None


def test_mark_event_failed(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"})
    store.mark_event(eid, "failed", error="something broke")
    event = store.get_event(eid)
    assert event["status"] == "failed"
    assert event["error"] == "something broke"


def test_next_pending_skips_non_pending(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"})
    store.mark_event(eid, "done")
    store.insert_event("triage_complete", {"relevant": True})
    event = store.next_pending_event()
    assert event["type"] == "triage_complete"


def test_get_events_by_status(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("email_received", {"msg_id": "a"})
    eid2 = store.insert_event("email_received", {"msg_id": "b"})
    store.mark_event(eid2, "failed", error="err")
    pending = store.get_events_by_status("pending")
    failed = store.get_events_by_status("failed")
    assert len(pending) == 1
    assert len(failed) == 1


def test_reset_event(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"})
    store.mark_event(eid, "failed", error="err")
    store.reset_event(eid)
    event = store.get_event(eid)
    assert event["status"] == "pending"
    assert event["error"] is None


def test_insert_review(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "abc123", "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z", "sender": "alice@example.com",
        "subject": "Hello", "body_text": "", "body_hash": "deadbeef",
    })
    eid = store.insert_event("triage_complete", {"relevant": True})
    rid = store.insert_review(eid, "abc123", "triage", {"relevant": True, "confidence": 0.6})
    assert rid == 1


def test_get_pending_reviews(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "abc123", "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z", "sender": "alice@example.com",
        "subject": "Hello", "body_text": "", "body_hash": "deadbeef",
    })
    eid = store.insert_event("triage_complete", {"relevant": True})
    store.insert_review(eid, "abc123", "triage", {"relevant": True, "confidence": 0.6})
    reviews = store.get_pending_reviews()
    assert len(reviews) == 1
    assert reviews[0]["stage"] == "triage"
    assert reviews[0]["sender"] == "alice@example.com"


def test_decide_review(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "abc123", "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z", "sender": "alice@example.com",
        "subject": "Hello", "body_text": "", "body_hash": "deadbeef",
    })
    eid = store.insert_event("triage_complete", {"relevant": True})
    rid = store.insert_review(eid, "abc123", "triage", {"relevant": True})
    store.decide_review(rid, "approved", reviewer_note="looks good")
    reviews = store.get_pending_reviews()
    assert len(reviews) == 0


def test_get_review(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "abc123", "message_id": "<msg@example.com>",
        "date": "2026-07-01T10:00:00Z", "sender": "alice@example.com",
        "subject": "Hello", "body_text": "", "body_hash": "deadbeef",
    })
    eid = store.insert_event("triage_complete", {"relevant": True})
    rid = store.insert_review(eid, "abc123", "triage", {"relevant": True, "confidence": 0.6})
    review = store.get_review(rid)
    assert review is not None
    assert review["stage"] == "triage"
    assert review["msg_id"] == "abc123"
    assert store.get_review(999) is None


def test_insert_audit_entry(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"}, source="webhook")
    aid = store.insert_audit_entry(eid, "triage", "You are a triage agent...", "webhook")
    assert aid == 1


def test_update_audit_entry(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"})
    aid = store.insert_audit_entry(eid, "triage", "prompt text", "webhook")
    store.update_audit_entry(aid, output="GoHome output here", duration_ms=1500)
    entries = store.get_audit_entries(action="triage")
    assert entries[0]["output"] == "GoHome output here"
    assert entries[0]["duration_ms"] == 1500


def test_get_audit_entries(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "abc123"}, source="webhook")
    store.insert_audit_entry(eid, "triage", "prompt1", "webhook")
    store.insert_audit_entry(eid, "extract", "prompt2", "webhook")
    entries = store.get_audit_entries()
    assert len(entries) == 2


def test_get_audit_entries_filtered(tmp_path):
    store = Store(str(tmp_path / "state"))
    e1 = store.insert_event("email_received", {"msg_id": "a"}, source="webhook")
    e2 = store.insert_event("email_received", {"msg_id": "b"}, source="batch")
    store.insert_audit_entry(e1, "triage", "p1", "webhook")
    store.insert_audit_entry(e2, "triage", "p2", "batch")
    entries = store.get_audit_entries(source="webhook")
    assert len(entries) == 1
    entries = store.get_audit_entries(action="triage")
    assert len(entries) == 2


def test_get_audit_entries_paginated(tmp_path):
    store = Store(str(tmp_path / "state"))
    eid = store.insert_event("email_received", {"msg_id": "a"})
    for i in range(5):
        store.insert_audit_entry(eid, f"action{i}", f"prompt{i}", "batch")
    page1 = store.get_audit_entries(limit=3, offset=0)
    page2 = store.get_audit_entries(limit=3, offset=3)
    assert len(page1) == 3
    assert len(page2) == 2


def test_messages_without_events(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "m1", "message_id": "<m1@x.com>",
        "date": "2026-07-01T10:00:00Z", "sender": "a@x.com",
        "subject": "S1", "body_text": "", "body_hash": "h1",
    })
    store.insert_message({
        "msg_id": "m2", "message_id": "<m2@x.com>",
        "date": "2026-07-01T11:00:00Z", "sender": "b@x.com",
        "subject": "S2", "body_text": "", "body_hash": "h2",
    })
    store.insert_event("email_received", {"msg_id": "m1"}, source="batch")
    result = store.messages_without_events()
    assert result == ["m2"]


def test_get_stats(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "m1", "message_id": "<m1@x.com>",
        "date": "2026-07-01T10:00:00Z", "sender": "a@x.com",
        "subject": "S1", "body_text": "", "body_hash": "h1",
    })
    store.insert_event("email_received", {"msg_id": "m1"})
    e2 = store.insert_event("triage_complete", {"relevant": True})
    store.mark_event(e2, "done")
    stats = store.get_stats()
    assert stats["messages"] == 1
    assert stats["pending"] == 1
    assert stats["triaged"] == 1
    assert stats["reviews_pending"] == 0


def test_get_all_events(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("email_received", {"msg_id": "a"})
    store.insert_event("email_received", {"msg_id": "b"})
    eid3 = store.insert_event("email_received", {"msg_id": "c"})
    store.mark_event(eid3, "failed", error="err")
    all_events = store.get_all_events(limit=50, offset=0)
    assert len(all_events) == 3
    page = store.get_all_events(limit=2, offset=0)
    assert len(page) == 2


def test_next_pending_event_migrate_priority(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_event("email_received", {"msg_id": "a"})
    store.insert_event("wiki_upkeep", {})
    migrate_id = store.insert_event("wiki_migrate", {})
    write_id = store.insert_event("wiki_write", {"msg_id": "a"})

    # wiki_write is downstream of migration, so it drains first.
    assert store.next_pending_event()["id"] == write_id
    store.mark_event(write_id, "done")

    # Migration outranks both new upkeep and new ingestion.
    assert store.next_pending_event()["id"] == migrate_id
    store.mark_event(migrate_id, "done")

    assert store.next_pending_event()["type"] == "wiki_upkeep"


def test_type_priority_values_are_unique():
    values = list(Store._TYPE_PRIORITY.values())
    assert len(values) == len(set(values))


def test_delete_state_prefix(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.set_state("okf_snapshot_1", "a")
    store.set_state("okf_snapshot_2", "b")
    store.set_state("triage_confidence_threshold", "0.9")

    store.delete_state_prefix("okf_snapshot_")

    assert store.get_state("okf_snapshot_1") is None
    assert store.get_state("okf_snapshot_2") is None
    assert store.get_state("triage_confidence_threshold") == "0.9"


def test_delete_state_prefix_does_not_treat_wildcards_as_patterns(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.set_state("a_b", "literal underscore match")
    store.set_state("axb", "must survive")
    store.set_state("100%_off", "literal percent match")
    store.set_state("100pct_off", "must survive")

    store.delete_state_prefix("a_")
    store.delete_state_prefix("100%")

    assert store.get_state("a_b") is None
    assert store.get_state("100%_off") is None
    assert store.get_state("axb") == "must survive"
    assert store.get_state("100pct_off") == "must survive"


def test_get_events_by_parent(tmp_path):
    store = Store(str(tmp_path / "state"))
    parent = store.insert_event("wiki_migrate", {})
    child = store.insert_event("wiki_updated", {"migrate": True}, parent_id=parent)
    store.insert_event("wiki_updated", {"migrate": True})  # unrelated

    children = store.get_events_by_parent(parent)
    assert [c["id"] for c in children] == [child]


def test_get_events_by_parent_survives_a_backlog(tmp_path):
    """run_loop drains everything, so a child can fall outside any recent window."""
    store = Store(str(tmp_path / "state"))
    parent = store.insert_event("wiki_migrate", {})
    child = store.insert_event("wiki_updated", {"migrate": True}, parent_id=parent)
    for i in range(60):
        store.insert_event("email_received", {"msg_id": f"m{i}"})

    assert child not in [e["id"] for e in store.get_all_events(limit=50)]
    assert [c["id"] for c in store.get_events_by_parent(parent)] == [child]
