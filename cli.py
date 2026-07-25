# cli.py
import argparse
import json
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kumanikki",
        description="KumaNikki personal wiki pipeline",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("run", help="Sync emails and process pipeline")

    sub.add_parser("serve", help="Start web UI")
    sub.add_parser("webhook", help="Listen for new mail via JMAP EventSource")

    retry = sub.add_parser("retry", help="Retry a failed event")
    retry.add_argument("event_id", type=int, help="Event ID to retry")

    sub.add_parser("status", help="Show pipeline statistics")
    sub.add_parser("upkeep", help="Run wiki upkeep (find stale/duplicate/contradictory facts)")
    migrate = sub.add_parser(
        "migrate",
        help="One-shot OKF migration of existing wiki pages (runs once; rewrites, moves and deletes files)",
    )
    migrate.add_argument(
        "--force", action="store_true",
        help="Re-run even though the wiki has already been migrated (not idempotent)",
    )
    migrate.add_argument(
        "--yes", action="store_true", help="Skip the confirmation prompt",
    )
    sub.add_parser("start", help="Run everything: web UI, webhook listener, upkeep scheduler, event processor")

    return parser


def cmd_run():
    import config
    import sync
    import event_loop
    from store import Store

    store = Store(config.STATE_DIR)
    print("=== KumaNikki Pipeline ===\n")

    print("Syncing emails...")
    result = sync.sync_and_create_events(store, source="batch")
    print(f"  Fetched: {result['fetched']} new messages")
    print(f"  Events created: {result['events_created']}")

    print("\nProcessing events...")
    event_loop.run_loop(store)

    stats = store.get_stats()
    print(f"\nDone.")
    print(f"  Pending: {stats['pending']}  Triaged: {stats['triaged']}  Extracted: {stats['extracted']}  Written: {stats['written']}")
    print(f"  Failed: {stats['failed']}  Reviews: {stats['reviews_pending']}")


def cmd_serve():
    import web
    web.main()


def cmd_webhook():
    import webhook
    webhook.main()


def cmd_retry(event_id):
    import config
    import event_loop
    from store import Store

    store = Store(config.STATE_DIR)
    event = store.get_event(event_id)
    if not event:
        print(f"Event {event_id} not found.")
        sys.exit(1)
    if event["status"] != "failed":
        print(f"Event {event_id} is not failed (status: {event['status']}).")
        sys.exit(1)

    store.reset_event(event_id)
    print(f"Event {event_id} reset to pending. Processing...")
    event_loop.run_loop(store)
    print("Done.")


def cmd_status():
    import config
    from store import Store

    store = Store(config.STATE_DIR)
    stats = store.get_stats()

    print("=== KumaNikki Status ===\n")
    print(f"Messages:   {stats['messages']}")
    print(f"Pending:    {stats['pending']}")
    print(f"Triaged:    {stats['triaged']}")
    print(f"Extracted:  {stats['extracted']}")
    print(f"Written:    {stats['written']}")
    print(f"Failed:     {stats['failed']}")
    print(f"Reviews:    {stats['reviews_pending']}")

    last_sync = store.get_state("last_sync")
    if last_sync:
        print(f"\nLast sync: {last_sync}")


def cmd_upkeep():
    import config
    import event_loop
    from store import Store

    store = Store(config.STATE_DIR)
    print("=== KumaNikki Wiki Upkeep ===\n")
    print("Creating upkeep event...")
    store.insert_event("wiki_upkeep", {}, source="manual")
    print("Processing...")
    event_loop.run_loop(store)

    reviews = store.get_pending_reviews()
    upkeep_reviews = [r for r in reviews if r["stage"] == "upkeep"]
    print(f"\nDone. {len(upkeep_reviews)} upkeep issues found and queued for review.")


def cmd_migrate(force=False, yes=False):
    import config
    import event_loop
    from store import Store

    store = Store(config.STATE_DIR)
    print("=== KumaNikki Wiki Migration ===\n")
    print(f"This rewrites, moves and deletes pages in {config.WIKI_PATH}.")
    print("It is one-shot and NOT idempotent, and nothing here commits for you.")
    print(f"Commit {config.WIKI_PATH} in its own git repo first so you can undo this.\n")

    already = store.get_state("okf_migrated_at")
    if already and not force:
        print(f"Wiki was already migrated at {already}. Use --force to re-run.")
        return

    if not yes:
        answer = input("Type 'migrate' to proceed: ").strip()
        if answer != "migrate":
            print("Aborted.")
            return

    print("\nCreating migrate event...")
    eid = store.insert_event("wiki_migrate", {"force": force}, source="manual")
    print("Processing...")
    event_loop.run_loop(store)

    event = store.get_event(eid)
    if event["status"] == "failed":
        print(f"\nMigration failed: {event['error']}")
        sys.exit(1)

    # Looked up by parent, not by scanning a recent window: run_loop drains
    # every pending event, so a backlog can push this child far out of any
    # id-descending page and make a completed migration read as a no-op.
    updated = [e for e in store.get_events_by_parent(eid) if e["type"] == "wiki_updated"]
    if not updated:
        print("\nDone (nothing to migrate).")
        return

    payload = json.loads(updated[0]["payload"])
    count = payload.get("validation_error_count", 0)
    print(f"\nDone. {count} page(s) are not OKF-conformant after migration.")
    if count:
        # Reported, not enforced: nothing downstream re-checks these pages.
        for line in payload.get("validation_errors", []):
            print(f"  - {line}")
        shown = len(payload.get("validation_errors", []))
        if count > shown:
            print(f"  ... and {count - shown} more")
        print("\nFix these by hand or with `kumanikki upkeep`.")


def cmd_start():
    import threading
    import time
    import config
    import sync
    import event_loop
    import web
    from store import Store

    store = Store(config.STATE_DIR)
    print("=== KumaNikki ===\n")

    sync_lock = threading.Lock()

    def sync_poll():
        while True:
            interval = config.SYNC_INTERVAL_MINUTES
            val = store.get_state("sync_interval_minutes")
            if val:
                try:
                    interval = int(val)
                except ValueError:
                    pass

            try:
                if sync_lock.acquire(blocking=False):
                    try:
                        result = sync.sync_and_create_events(store, source="poll")
                        if result["fetched"] or result["events_created"]:
                            print(f"[poll] Synced {result['fetched']} new, {result['events_created']} events created")
                        event_loop.run_loop(store)
                    finally:
                        sync_lock.release()
            except Exception as e:
                print(f"[poll] Error: {e}")

            time.sleep(interval * 60)

    print(f"Starting sync poller (every {config.SYNC_INTERVAL_MINUTES}m)...")
    poll_thread = threading.Thread(target=sync_poll, daemon=True)
    poll_thread.start()

    # Upkeep scheduler thread
    interval_hours = config.UPKEEP_INTERVAL_HOURS
    print(f"Starting upkeep scheduler (every {interval_hours}h)...")

    def upkeep_scheduler():
        while True:
            time.sleep(interval_hours * 3600)
            try:
                print("[upkeep] Creating scheduled wiki_upkeep event...")
                store.insert_event("wiki_upkeep", {}, source="scheduler")
            except Exception as e:
                print(f"[upkeep] Error: {e}")

    upkeep_thread = threading.Thread(target=upkeep_scheduler, daemon=True)
    upkeep_thread.start()

    # Web UI (main thread)
    print(f"Starting web UI on port {config.WEB_PORT}...")
    web.main()


def main():
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    commands = {
        "run": cmd_run,
        "serve": cmd_serve,
        "webhook": cmd_webhook,
        "retry": lambda: cmd_retry(args.event_id),
        "status": cmd_status,
        "upkeep": cmd_upkeep,
        "migrate": lambda: cmd_migrate(force=args.force, yes=args.yes),
        "start": cmd_start,
    }

    commands[args.command]()


if __name__ == "__main__":
    main()
