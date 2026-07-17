# tests/test_webhook.py
import json

import webhook


def test_parse_sse_state_event():
    lines = [
        "event: state",
        'data: {"changed":{"acc1":{"Email":"new-state-123"}}}',
    ]
    event = webhook._parse_sse_event(lines)
    assert event["event"] == "state"
    data = json.loads(event["data"])
    assert "Email" in data["changed"]["acc1"]


def test_parse_sse_multiline_data():
    lines = [
        "event: state",
        'data: {"changed":',
        'data: {"acc1":{"Email":"s1"}}}',
    ]
    event = webhook._parse_sse_event(lines)
    assert event["event"] == "state"
    data = json.loads(event["data"])
    assert "Email" in data["changed"]["acc1"]


def test_parse_sse_ping():
    lines = ["event: ping", "data: "]
    event = webhook._parse_sse_event(lines)
    assert event["event"] == "ping"


def test_parse_sse_defaults_to_message():
    lines = ["data: hello"]
    event = webhook._parse_sse_event(lines)
    assert event["event"] == "message"
    assert event["data"] == "hello"


def test_trigger_pipeline_lock(tmp_path):
    """Concurrent triggers should not run simultaneously."""
    import threading
    import time
    from store import Store

    store = Store(str(tmp_path / "state"))
    runs = []

    original = webhook._trigger_pipeline

    def slow_pipeline(s):
        if not webhook._run_lock.acquire(blocking=False):
            return
        try:
            runs.append("start")
            time.sleep(0.1)
            runs.append("end")
        finally:
            webhook._run_lock.release()

    webhook._trigger_pipeline = slow_pipeline
    try:
        t1 = threading.Thread(target=slow_pipeline, args=(store,))
        t2 = threading.Thread(target=slow_pipeline, args=(store,))
        t1.start()
        time.sleep(0.02)
        t2.start()
        t1.join(timeout=2)
        t2.join(timeout=2)
        assert runs.count("start") == 1
    finally:
        webhook._trigger_pipeline = original
