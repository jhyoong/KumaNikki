# event_loop.py
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import config
import gohome
import validate


def _load_prompt_template(name: str) -> str:
    path = os.path.join(config.PROMPTS_DIR, f"{name}.txt")
    with open(path) as f:
        return f.read()


def _load_guidelines() -> str:
    if os.path.exists(config.GUIDELINES_PATH):
        with open(config.GUIDELINES_PATH) as f:
            return f.read()
    return ""


def _get_threshold(store, key: str, default: float) -> float:
    val = store.get_state(key)
    if val is not None:
        try:
            return float(val)
        except ValueError:
            pass
    return default


def non_page_markdown() -> set[str]:
    """Markdown inside WIKI_PATH that is not a wiki page.

    These live at the wiki root and will never carry OKF frontmatter, but
    they sit inside the tree that validate rglobs. GoHome rewrites the
    guidelines file on every review decision, so without this a failed
    wiki_write would see it as "touched" on retry and fail forever against
    its deliberately-frozen snapshot. The guidelines name is derived from
    config so a reconfigured GUIDELINES_PATH stays correct.
    """
    return {Path(config.GUIDELINES_PATH).name, "SCHEMA.md"}


def _snapshot_key(event_id: int) -> str:
    return f"okf_snapshot_{event_id}"


def _pre_write_snapshot(store, event_id: int, wiki_dir: Path) -> dict[Path, int]:
    """The wiki's mtimes as of the FIRST attempt at this event.

    Re-snapshotting on retry would treat a bad page left behind by a failed
    attempt as pre-existing, so nothing would ever re-validate it and the
    retry would report success over a non-conformant wiki. Persisting the
    original snapshot keeps that page in scope until it is actually fixed.
    """
    raw = store.get_state(_snapshot_key(event_id))
    if raw is not None:
        try:
            stored = json.loads(raw)
            return {Path(p): mtime for p, mtime in stored.items()}
        except (ValueError, AttributeError):
            pass  # Corrupt; fall through and take a fresh one.

    snapshot = validate.snapshot_mtimes(wiki_dir)
    store.set_state(
        _snapshot_key(event_id),
        json.dumps({str(p): mtime for p, mtime in snapshot.items()}),
    )
    return snapshot


def clear_snapshot(store, event_id: int) -> None:
    store.delete_state(_snapshot_key(event_id))


def build_triage_prompt(msg: dict, guidelines: str) -> str:
    template = _load_prompt_template("triage")
    return template.format(
        sender=msg["sender"],
        subject=msg["subject"] or "",
        body=msg["body_text"] or "",
        guidelines=guidelines,
    )


def build_wiki_write_prompt(msg: dict) -> str:
    template = _load_prompt_template("wiki_write")
    return template.format(
        sender=msg["sender"],
        subject=msg["subject"] or "",
        date=msg["date"],
        body=msg["body_text"] or "",
        msg_id=msg.get("msg_id", msg.get("message_id", "")),
    )


def build_guidelines_update_prompt(review_decision: dict) -> str:
    template = _load_prompt_template("guidelines_update")
    return template.format(
        action=review_decision["action"],
        stage=review_decision["stage"],
        sender=review_decision.get("sender", ""),
        subject=review_decision.get("subject", ""),
        reviewer_note=review_decision.get("reviewer_note", ""),
        content=json.dumps(review_decision.get("content", {}), indent=2),
    )


def build_upkeep_prompt() -> str:
    return _load_prompt_template("upkeep")


def build_migrate_prompt() -> str:
    return _load_prompt_template("upkeep_migrate")


def build_upkeep_fix_prompt(issue: dict, reviewer_note: str) -> str:
    template = _load_prompt_template("upkeep_fix")
    return template.format(
        type=issue.get("type", ""),
        description=issue.get("description", ""),
        affected_pages=", ".join(issue.get("affected_pages", [])),
        suggested_fix=issue.get("suggested_fix", ""),
        reviewer_note=reviewer_note,
    )


def handle_email_received(store, event):
    payload = json.loads(event["payload"])
    msg = store.get_message(payload["msg_id"])
    if not msg:
        raise ValueError(f"message not found: {payload['msg_id']}")

    guidelines = _load_guidelines()
    prompt = build_triage_prompt(msg, guidelines)

    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="triage",
        prompt=prompt,
        source=event.get("source"),
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome triage failed (exit {result.exit_code}): {result.output}")

    triage_result = json.loads(result.output)
    triage_result["msg_id"] = payload["msg_id"]

    store.insert_event("triage_complete", triage_result, source=event.get("source"), parent_id=event["id"])


def handle_triage_complete(store, event):
    payload = json.loads(event["payload"])
    msg_id = payload["msg_id"]
    relevant = payload.get("relevant", False)
    confidence = payload.get("confidence", 0.0)

    threshold = _get_threshold(store, "triage_confidence_threshold", config.TRIAGE_CONFIDENCE_THRESHOLD)

    if confidence < threshold:
        store.insert_review(
            event["id"], msg_id, "triage",
            {"relevant": relevant, "confidence": confidence, "reason": payload.get("reason", "")},
        )
        return

    if not relevant:
        return

    store.insert_event(
        "wiki_write",
        {"msg_id": msg_id},
        source=event.get("source"),
        parent_id=event["id"],
    )


def handle_review_decided(store, event):
    payload = json.loads(event["payload"])
    review_id = payload["review_id"]
    action = payload["action"]
    reviewer_note = payload.get("reviewer_note", "")

    review = store.get_review(review_id)
    if not review:
        raise ValueError(f"review not found: {review_id}")

    content = json.loads(review["content"])
    msg = store.get_message(review["msg_id"])

    if action == "approved":
        if review["stage"] == "triage":
            store.insert_event(
                "wiki_write",
                {"msg_id": review["msg_id"]},
                source="user", parent_id=event["id"],
            )
        elif review["stage"] == "upkeep":
            store.insert_event(
                "wiki_upkeep_fix",
                {"issue": content, "reviewer_note": reviewer_note},
                source="user", parent_id=event["id"],
            )

    if review["stage"] == "triage":
        guidelines_content = dict(content)
        guidelines_content.pop("relevant", None)

        guidelines_payload = {
            "action": action,
            "stage": review["stage"],
            "sender": msg["sender"] if msg else "",
            "subject": msg["subject"] if msg else "",
            "reviewer_note": reviewer_note,
            "content": guidelines_content,
        }
        store.insert_event(
            "guidelines_update", guidelines_payload,
            source="user", parent_id=event["id"],
        )


def handle_wiki_write(store, event):
    payload = json.loads(event["payload"])
    msg_id = payload["msg_id"]
    msg = store.get_message(msg_id)
    if not msg:
        raise ValueError(f"message not found: {msg_id}")

    wiki_dir = Path(config.WIKI_PATH)
    before = _pre_write_snapshot(store, event["id"], wiki_dir)

    prompt = build_wiki_write_prompt(msg)
    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="wiki_write",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome wiki write failed (exit {result.exit_code}): {result.output}")

    validate.validate_after_write(
        wiki_dir, before, check_duplicates=True, exclude=non_page_markdown()
    )
    clear_snapshot(store, event["id"])

    store.insert_event(
        "wiki_updated",
        {"msg_id": msg_id},
        source=event.get("source"), parent_id=event["id"],
    )


def handle_wiki_updated(store, event):
    pass


def handle_guidelines_update(store, event):
    payload = json.loads(event["payload"])
    prompt = build_guidelines_update_prompt(payload)
    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="guidelines_update",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome guidelines update failed (exit {result.exit_code}): {result.output}")


def handle_wiki_upkeep_fix(store, event):
    payload = json.loads(event["payload"])
    issue = payload["issue"]
    reviewer_note = payload.get("reviewer_note", "")

    wiki_dir = Path(config.WIKI_PATH)
    before = _pre_write_snapshot(store, event["id"], wiki_dir)

    prompt = build_upkeep_fix_prompt(issue, reviewer_note)
    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="upkeep_fix",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome upkeep fix failed (exit {result.exit_code}): {result.output}")

    # An upkeep fix consolidates pages, so shared sources are expected here.
    validate.validate_after_write(
        wiki_dir, before, check_duplicates=False, exclude=non_page_markdown()
    )
    clear_snapshot(store, event["id"])

    store.insert_event(
        "wiki_updated",
        {"upkeep_fix": True},
        source=event.get("source"), parent_id=event["id"],
    )


MIGRATED_AT_KEY = "okf_migrated_at"


def handle_wiki_migrate(store, event):
    payload = json.loads(event["payload"]) if event["payload"] else {}

    # The migrate prompt deletes duplicate pages, moves files between
    # directories and rewrites index.md from scratch. None of that is
    # idempotent, so a second run is destructive rather than merely wasteful.
    if store.get_state(MIGRATED_AT_KEY) and not payload.get("force"):
        print(f"[migrate] Wiki already migrated at {store.get_state(MIGRATED_AT_KEY)}; skipping.")
        return

    wiki_dir = Path(config.WIKI_PATH)
    prompt = build_migrate_prompt()

    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="migrate",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome migrate failed (exit {result.exit_code}): {result.output}")

    # Stamped here, not at the end: GoHome has already rewritten the wiki, so
    # anything that throws below must not leave the event retryable into a
    # second destructive pass.
    store.set_state(MIGRATED_AT_KEY, datetime.now(timezone.utc).isoformat())

    # Every persisted snapshot predates the rewrite, so a wiki_write that failed
    # before the migration would retry against a stale baseline: changed_files
    # would hand it every page the migration touched and it could never pass.
    store.delete_state_prefix("okf_snapshot_")

    # Unlike wiki_write and wiki_upkeep_fix, this REPORTS conformance rather
    # than enforcing it. Migration rewrites the whole wiki at once and nothing
    # rolls back, so raising on one bad page would fail the entire migration
    # while leaving every other converted page on disk. Nothing downstream
    # re-checks these pages, so the scan below is the only account of what the
    # migration left non-conformant -- it is recorded, not acted on.
    errors = validate.validate_wiki_dir(
        wiki_dir, base=wiki_dir, exclude=non_page_markdown()
    )

    store.insert_event(
        "wiki_updated",
        {
            "migrate": True,
            "validation_error_count": len(errors),
            "validation_errors": errors[:validate.MAX_REPORTED_ERRORS],
        },
        source=event.get("source"), parent_id=event["id"],
    )


def handle_wiki_upkeep(store, event):
    prompt = build_upkeep_prompt()

    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="upkeep",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome upkeep failed (exit {result.exit_code}): {result.output}")

    issues_path = os.path.join(config.WIKI_PATH, "wiki_issues.json")
    if not os.path.exists(issues_path):
        return

    with open(issues_path) as f:
        issues = json.load(f)

    for issue in issues:
        store.insert_review(
            event["id"], "", "upkeep",
            {
                "type": issue.get("type", ""),
                "description": issue.get("description", ""),
                "affected_pages": issue.get("affected_pages", []),
            },
        )


HANDLERS = {
    "email_received": handle_email_received,
    "triage_complete": handle_triage_complete,
    "review_decided": handle_review_decided,
    "wiki_write": handle_wiki_write,
    "wiki_updated": handle_wiki_updated,
    "guidelines_update": handle_guidelines_update,
    "wiki_upkeep": handle_wiki_upkeep,
    "wiki_upkeep_fix": handle_wiki_upkeep_fix,
    "wiki_migrate": handle_wiki_migrate,
}


def process_next_event(store) -> bool:
    event = store.next_pending_event()
    if not event:
        return False

    store.mark_event(event["id"], "processing")

    handler = HANDLERS.get(event["type"])
    if not handler:
        store.mark_event(event["id"], "failed", error=f"unknown event type: {event['type']}")
        return True

    try:
        handler(store, event)
        store.mark_event(event["id"], "done")
    except Exception as e:
        store.mark_event(event["id"], "failed", error=str(e))

    return True


def run_loop(store):
    while process_next_event(store):
        pass
