# web.py
import json
import os
import pathlib
import threading
import time

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

import mistune

import config
import event_loop
from store import Store


class ReviewAction(BaseModel):
    action: str
    note: str | None = None


class SettingsUpdate(BaseModel):
    triage_confidence_threshold: float | None = None
    sync_interval_minutes: int | None = None


class PromptUpdate(BaseModel):
    content: str


# Module-level variables for pipeline management
_pipeline_lock = threading.Lock()
_pipeline_running = False


def start_background_processor(app):
    """Poll for new emails and process pending events on a configurable interval."""
    def processor():
        import sync
        while True:
            interval = config.SYNC_INTERVAL_MINUTES
            val = app.state.store.get_state("sync_interval_minutes")
            if val:
                try:
                    interval = int(val)
                except ValueError:
                    pass

            try:
                s = app.state.store
                result = sync.sync_and_create_events(s, source="poll")
                if result["fetched"] or result["events_created"]:
                    print(f"[web] Synced {result['fetched']} new, {result['events_created']} events created")
                pending = s.get_events_by_status("pending")
                if pending:
                    print(f"[web] Processing {len(pending)} pending events...")
                    event_loop.run_loop(s)
            except Exception as e:
                print(f"[web] Background processor error: {e}")

            time.sleep(interval * 60)

    thread = threading.Thread(target=processor, daemon=True)
    thread.start()
    print(f"[web] Background processor started (polling every {config.SYNC_INTERVAL_MINUTES}m)")
    return thread


def trigger_pipeline(app):
    """Run the event processing loop in a background thread."""
    global _pipeline_running
    if not _pipeline_lock.acquire(blocking=False):
        print("[web] Pipeline already running, skipping trigger")
        return
    
    try:
        _pipeline_running = True
        s = app.state.store
        print("[web] Starting event processing loop...")
        event_loop.run_loop(s)
        print("[web] Event processing loop completed")
    except Exception as e:
        print(f"[web] Pipeline error: {e}")
    finally:
        _pipeline_running = False
        _pipeline_lock.release()


def create_app(
    store: Store | None = None,
    wiki_path: str | None = None,
) -> FastAPI:
    app = FastAPI(title="KumaNikki")
    app.state.store = store if store is not None else Store(config.STATE_DIR)
    resolved_wiki = pathlib.Path(wiki_path if wiki_path is not None else config.WIKI_PATH).resolve()

    def get_store() -> Store:
        return app.state.store

    # --- HTML page ---

    @app.get("/", response_class=HTMLResponse)
    def index():
        template_path = os.path.join(os.path.dirname(__file__), "templates", "dashboard.html")
        with open(template_path) as f:
            return f.read()

    # --- API: Reviews ---

    @app.get("/api/reviews")
    def list_reviews():
        s = get_store()
        return s.get_pending_reviews()

    @app.post("/api/reviews/{review_id}")
    def decide_review(review_id: int, body: ReviewAction):
        s = get_store()
        if body.action not in ("approve", "reject"):
            raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")

        status = "approved" if body.action == "approve" else "rejected"
        s.decide_review(review_id, status, reviewer_note=body.note)

        review = s.get_review(review_id)
        if review:
            s.insert_event(
                "review_decided",
                {
                    "review_id": review_id,
                    "action": status,
                    "reviewer_note": body.note or "",
                },
                source="user",
            )
            threading.Thread(target=trigger_pipeline, args=(app,), daemon=True).start()

        return {"status": "ok"}

    # --- API: Events ---

    @app.get("/api/events")
    def list_events(
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ):
        s = get_store()
        if status:
            events = s.get_events_by_status(status)
            return events[offset : offset + limit]
        return s.get_all_events(limit=limit, offset=offset)

    @app.post("/api/events/{event_id}/retry")
    def retry_event(event_id: int):
        s = get_store()
        event = s.get_event(event_id)
        if not event:
            raise HTTPException(status_code=404, detail="event not found")
        if event["status"] != "failed":
            raise HTTPException(status_code=400, detail="only failed events can be retried")

        # Reset the event to pending
        s.reset_event(event_id)
        print(f"[web] Event {event_id} reset to pending, triggering pipeline...")

        # Trigger the pipeline in a background thread
        threading.Thread(target=trigger_pipeline, args=(app,), daemon=True).start()

        return {"status": "ok"}

    @app.post("/api/events/{event_id}/dismiss")
    def dismiss_event(event_id: int):
        s = get_store()
        event = s.get_event(event_id)
        if not event:
            raise HTTPException(status_code=404, detail="event not found")
        if event["status"] != "failed":
            raise HTTPException(status_code=400, detail="only failed events can be dismissed")
        s.mark_event(event_id, "dismissed")
        # The event will never be retried, so its retry snapshot (every .md path
        # and mtime in the wiki) would otherwise sit in the state table forever.
        event_loop._clear_snapshot(s, event_id)
        print(f"[web] Event {event_id} dismissed")
        return {"status": "ok"}

    @app.post("/api/upkeep")
    def trigger_upkeep():
        s = get_store()
        s.insert_event("wiki_upkeep", {}, source="manual")
        threading.Thread(target=trigger_pipeline, args=(app,), daemon=True).start()
        return {"status": "ok"}

    @app.post("/api/migrate")
    def trigger_migrate():
        s = get_store()
        s.insert_event("wiki_migrate", {}, source="manual")
        threading.Thread(target=trigger_pipeline, args=(app,), daemon=True).start()
        return {"status": "ok"}

    # --- API: Audit ---

    @app.get("/api/audit")
    def list_audit(
        action: str | None = None,
        source: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ):
        s = get_store()
        return s.get_audit_entries_enriched(action=action, source=source, limit=limit, offset=offset)

    # --- API: Stats ---

    @app.get("/api/stats")
    def stats():
        s = get_store()
        return s.get_stats()

    # --- API: Settings ---

    @app.get("/api/settings")
    def get_settings():
        s = get_store()
        triage = s.get_state("triage_confidence_threshold")
        sync_interval = s.get_state("sync_interval_minutes")
        return {
            "triage_confidence_threshold": float(triage) if triage else config.TRIAGE_CONFIDENCE_THRESHOLD,
            "sync_interval_minutes": int(sync_interval) if sync_interval else config.SYNC_INTERVAL_MINUTES,
        }

    @app.post("/api/settings")
    def update_settings(body: SettingsUpdate):
        s = get_store()
        if body.triage_confidence_threshold is not None:
            if not 0.0 <= body.triage_confidence_threshold <= 1.0:
                raise HTTPException(status_code=400, detail="triage threshold must be between 0.0 and 1.0")
            s.set_state("triage_confidence_threshold", str(body.triage_confidence_threshold))
        if body.sync_interval_minutes is not None:
            if body.sync_interval_minutes < 1:
                raise HTTPException(status_code=400, detail="sync interval must be at least 1 minute")
            s.set_state("sync_interval_minutes", str(body.sync_interval_minutes))
        return {"status": "ok"}

    # --- API: Wiki ---

    @app.get("/api/wiki/tree")
    def wiki_tree():
        if not resolved_wiki.is_dir():
            return []
        return _build_tree(resolved_wiki)

    @app.get("/api/wiki/file")
    def wiki_file(path: str):
        if not path.endswith(".md"):
            raise HTTPException(status_code=400, detail="only .md files are supported")
        full = (resolved_wiki / path).resolve()
        if not str(full).startswith(str(resolved_wiki) + os.sep) and full != resolved_wiki:
            raise HTTPException(status_code=403, detail="path outside wiki directory")
        if not full.is_file():
            raise HTTPException(status_code=404, detail="file not found")
        text = full.read_text()
        html = mistune.html(text)
        return {"html": html, "path": path}

    # --- API: Prompts ---

    @app.get("/api/prompts")
    def list_prompts():
        prompts_dir = pathlib.Path(config.PROMPTS_DIR)
        if not prompts_dir.is_dir():
            return []
        return [f.stem for f in sorted(prompts_dir.glob("*.txt"))]

    @app.get("/api/prompts/{name}")
    def get_prompt(name: str):
        if "/" in name or "\\" in name or ".." in name:
            raise HTTPException(status_code=400, detail="invalid prompt name")
        prompt_file = pathlib.Path(config.PROMPTS_DIR) / f"{name}.txt"
        if not prompt_file.is_file():
            raise HTTPException(status_code=404, detail="prompt not found")
        return {"name": name, "content": prompt_file.read_text()}

    @app.put("/api/prompts/{name}")
    def update_prompt(name: str, body: PromptUpdate):
        if "/" in name or "\\" in name or ".." in name:
            raise HTTPException(status_code=400, detail="invalid prompt name")
        prompt_file = pathlib.Path(config.PROMPTS_DIR) / f"{name}.txt"
        if not prompt_file.is_file():
            raise HTTPException(status_code=404, detail="prompt not found")
        prompt_file.write_text(body.content)
        return {"status": "ok"}

    # --- API: Guidelines ---

    @app.get("/api/guidelines")
    def get_guidelines():
        guidelines_path = resolved_wiki / "EMAIL_APPROVAL_GUIDELINES.md"
        if not guidelines_path.is_file():
            return {"html": "<p>No guidelines file found.</p>", "path": str(guidelines_path)}
        text = guidelines_path.read_text()
        html = mistune.html(text)
        return {"html": html, "path": str(guidelines_path)}

    return app


def _build_tree(base: pathlib.Path, rel: pathlib.Path | None = None) -> list[dict]:
    if rel is None:
        rel = pathlib.Path()
    current = base / rel
    if not current.is_dir():
        return []
    entries: list[dict] = []
    for item in sorted(current.iterdir()):
        if item.name.startswith("."):
            continue
        rel_path = rel / item.name
        if item.is_dir():
            children = _build_tree(base, rel_path)
            if children:
                entries.append({"name": item.name, "type": "dir", "path": str(rel_path), "children": children})
        elif item.is_file() and item.suffix == ".md":
            entries.append({"name": item.name, "type": "file", "path": str(rel_path)})
    return entries


def main():
    print(f"=== KumaNikki Web UI ===")
    print(f"Starting on port {config.WEB_PORT}")
    app = create_app()
    
    # Start background processor to handle pending events
    start_background_processor(app)
    
    uvicorn.run(app, host=config.WEB_HOST, port=config.WEB_PORT)
