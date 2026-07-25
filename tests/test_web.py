# tests/test_web.py
from fastapi.testclient import TestClient

from store import Store


def _setup_store(tmp_path):
    store = Store(str(tmp_path / "state"))
    store.insert_message({
        "msg_id": "msg1",
        "message_id": "<msg1@example.com>",
        "date": "2026-07-01T10:00:00Z",
        "sender": "alice@example.com",
        "subject": "Invoice for July",
        "body_text": "You paid $50 for service X",
        "body_hash": "hash1",
    })
    return store


def _setup_store_with_review(tmp_path):
    store = _setup_store(tmp_path)
    eid = store.insert_event("triage_complete", {"msg_id": "msg1", "relevant": True, "confidence": 0.5})
    store.insert_review(eid, "msg1", "triage", {"relevant": True, "confidence": 0.5, "reason": "uncertain"})
    return store


def test_api_reviews_list(tmp_path):
    store = _setup_store_with_review(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/api/reviews")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["sender"] == "alice@example.com"


def test_api_reviews_approve(tmp_path):
    store = _setup_store_with_review(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    reviews = client.get("/api/reviews").json()
    rid = reviews[0]["id"]
    resp = client.post(f"/api/reviews/{rid}", json={"action": "approve"})
    assert resp.status_code == 200
    pending = store.get_pending_reviews()
    assert len(pending) == 0


def test_api_reviews_reject(tmp_path):
    store = _setup_store_with_review(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    reviews = client.get("/api/reviews").json()
    rid = reviews[0]["id"]
    resp = client.post(f"/api/reviews/{rid}", json={"action": "reject", "note": "spam"})
    assert resp.status_code == 200
    review = store.get_review(rid)
    assert review["status"] == "rejected"
    assert review["reviewer_note"] == "spam"


def test_api_stats(tmp_path):
    store = _setup_store(tmp_path)
    store.insert_event("email_received", {"msg_id": "msg1"}, source="test")
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/api/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert "messages" in data
    assert "pending" in data


def test_api_audit(tmp_path):
    store = _setup_store(tmp_path)
    eid = store.insert_event("email_received", {"msg_id": "msg1"}, source="webhook")
    store.insert_audit_entry(eid, "triage", "test prompt", "webhook")
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/api/audit")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["action"] == "triage"


def test_api_audit_includes_event_data(tmp_path):
    store = _setup_store(tmp_path)
    eid = store.insert_event(
        "email_received",
        {"msg_id": "msg1"},
        source="webhook",
    )
    audit_id = store.insert_audit_entry(eid, "triage", "test prompt", "webhook")
    import json
    store.update_audit_entry(
        audit_id,
        output=json.dumps({"relevant": True, "confidence": 0.85, "reason": "receipt"}),
        duration_ms=100,
    )
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/api/audit")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["confidence"] == 0.85
    assert data[0]["relevant"] is True


def test_api_event_retry(tmp_path):
    store = _setup_store(tmp_path)
    eid = store.insert_event("email_received", {"msg_id": "msg1"})
    store.mark_event(eid, "failed", error="test error")
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post(f"/api/events/{eid}/retry")
    assert resp.status_code == 200
    event = store.get_event(eid)
    assert event["status"] == "pending"


def test_api_event_dismiss(tmp_path):
    store = _setup_store(tmp_path)
    eid = store.insert_event("wiki_write", {"msg_id": ""})
    store.mark_event(eid, "failed", error="message not found: ")
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post(f"/api/events/{eid}/dismiss")
    assert resp.status_code == 200
    event = store.get_event(eid)
    assert event["status"] == "dismissed"


def test_api_event_dismiss_rejects_non_failed(tmp_path):
    store = _setup_store(tmp_path)
    eid = store.insert_event("email_received", {"msg_id": "msg1"})
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post(f"/api/events/{eid}/dismiss")
    assert resp.status_code == 400


def test_api_wiki_tree(tmp_path):
    store = _setup_store(tmp_path)
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "index.md").write_text("# Home\n")
    (wiki / "profile").mkdir()
    (wiki / "profile" / "me.md").write_text("# Me\n")
    import web
    app = web.create_app(store, wiki_path=str(wiki))
    client = TestClient(app)
    resp = client.get("/api/wiki/tree")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) > 0


def test_api_wiki_file(tmp_path):
    store = _setup_store(tmp_path)
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "index.md").write_text("# Home\nWelcome to the wiki.")
    import web
    app = web.create_app(store, wiki_path=str(wiki))
    client = TestClient(app)
    resp = client.get("/api/wiki/file?path=index.md")
    assert resp.status_code == 200
    data = resp.json()
    assert "<h1>" in data["html"]


def test_serve_pages(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_api_settings_get(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert "triage_confidence_threshold" in data


def test_api_settings_update(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post("/api/settings", json={
        "triage_confidence_threshold": 0.85,
    })
    assert resp.status_code == 200
    assert store.get_state("triage_confidence_threshold") == "0.85"


def test_api_prompts_list(tmp_path):
    store = _setup_store(tmp_path)
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "triage.txt").write_text("triage prompt")
    (prompts_dir / "extract.txt").write_text("extract prompt")
    import web
    import config
    original = config.PROMPTS_DIR
    config.PROMPTS_DIR = str(prompts_dir)
    try:
        app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
        client = TestClient(app)
        resp = client.get("/api/prompts")
        assert resp.status_code == 200
        data = resp.json()
        assert "triage" in data
        assert "extract" in data
    finally:
        config.PROMPTS_DIR = original


def test_api_prompts_get(tmp_path):
    store = _setup_store(tmp_path)
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "triage.txt").write_text("triage prompt content")
    import web
    import config
    original = config.PROMPTS_DIR
    config.PROMPTS_DIR = str(prompts_dir)
    try:
        app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
        client = TestClient(app)
        resp = client.get("/api/prompts/triage")
        assert resp.status_code == 200
        data = resp.json()
        assert data["content"] == "triage prompt content"
    finally:
        config.PROMPTS_DIR = original


def test_api_prompts_put(tmp_path):
    store = _setup_store(tmp_path)
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "triage.txt").write_text("old content")
    import web
    import config
    original = config.PROMPTS_DIR
    config.PROMPTS_DIR = str(prompts_dir)
    try:
        app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
        client = TestClient(app)
        resp = client.put("/api/prompts/triage", json={"content": "new content"})
        assert resp.status_code == 200
        assert (prompts_dir / "triage.txt").read_text() == "new content"
    finally:
        config.PROMPTS_DIR = original


def test_api_prompts_put_invalid_name(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.put("/api/prompts/..passwd", json={"content": "hack"})
    assert resp.status_code == 400


def test_api_upkeep_trigger(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post("/api/upkeep")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    events = store.get_all_events()
    assert any(e["type"] == "wiki_upkeep" for e in events)


def test_api_settings_get_includes_sync_interval(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert "sync_interval_minutes" in data
    assert data["sync_interval_minutes"] == 5


def test_api_settings_update_sync_interval(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post("/api/settings", json={"sync_interval_minutes": 10})
    assert resp.status_code == 200
    assert store.get_state("sync_interval_minutes") == "10"


def test_api_settings_reject_invalid_sync_interval(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post("/api/settings", json={"sync_interval_minutes": 0})
    assert resp.status_code == 400


def test_api_guidelines(tmp_path):
    store = _setup_store(tmp_path)
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "EMAIL_APPROVAL_GUIDELINES.md").write_text("# Guidelines\n\n- Approve receipts")
    import web
    app = web.create_app(store, wiki_path=str(wiki))
    client = TestClient(app)
    resp = client.get("/api/guidelines")
    assert resp.status_code == 200
    data = resp.json()
    assert "<h1>" in data["html"]


def test_api_migrate_trigger(tmp_path, monkeypatch):
    store = _setup_store(tmp_path)
    import web
    monkeypatch.setattr(web, "trigger_pipeline", lambda app: None)
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post("/api/migrate")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    migrates = [e for e in store.get_events_by_status("pending") if e["type"] == "wiki_migrate"]
    assert len(migrates) == 1
    # Matches the sibling /api/upkeep so the audit source filter stays coherent.
    assert migrates[0]["source"] == "manual"


def test_api_event_dismiss_clears_okf_snapshot(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    eid = store.insert_event("wiki_write", {"msg_id": "msg1"})
    store.mark_event(eid, "failed", error="boom")
    store.set_state(f"okf_snapshot_{eid}", "{}")

    resp = client.post(f"/api/events/{eid}/dismiss")

    assert resp.status_code == 200
    assert store.get_state(f"okf_snapshot_{eid}") is None
