# webhook.py
import json
import threading
import time

import httpx

import config
import jmap
import sync
import event_loop
from store import Store


_run_lock = threading.Lock()


def _trigger_pipeline(store):
    if not _run_lock.acquire(blocking=False):
        return
    try:
        sync.sync_and_create_events(store, source="eventsource")
        event_loop.run_loop(store)
    except Exception as e:
        print(f"[eventsource] Pipeline error: {e}")
    finally:
        _run_lock.release()


def _parse_sse_event(lines: list[str]) -> dict:
    event = {"event": "message", "data": ""}
    for line in lines:
        if line.startswith("event:"):
            event["event"] = line[6:].strip()
        elif line.startswith("data:"):
            if event["data"]:
                event["data"] += "\n"
            event["data"] += line[5:].strip()
    return event


def listen(store: Store):
    jmap.patch_dns(config.STALWART_URL)
    auth = (config.STALWART_USERNAME, config.STALWART_PASSWORD)
    backoff = 1

    while True:
        try:
            with httpx.Client(follow_redirects=True, verify=False, timeout=None) as client:
                session = jmap.get_session(client, config.STALWART_URL, *auth)
                if not session:
                    raise RuntimeError("Could not authenticate with Stalwart")

                es_url = session["eventSourceUrl"]
                es_url = es_url.replace("{types}", "Email")
                es_url = es_url.replace("{closeafter}", "no")
                es_url = es_url.replace("{ping}", "60")

                print(f"[eventsource] Connected")
                backoff = 1

                with client.stream("GET", es_url, auth=auth) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"EventSource returned HTTP {resp.status_code}")

                    buf = []
                    for line in resp.iter_lines():
                        if line == "":
                            if buf:
                                event = _parse_sse_event(buf)
                                buf = []
                                if event["event"] == "state" and event["data"]:
                                    try:
                                        data = json.loads(event["data"])
                                        changed = data.get("changed", {})
                                        for types in changed.values():
                                            if "Email" in types:
                                                print("[eventsource] Email state changed, triggering pipeline")
                                                threading.Thread(
                                                    target=_trigger_pipeline,
                                                    args=(store,),
                                                    daemon=True,
                                                ).start()
                                                break
                                    except json.JSONDecodeError:
                                        pass
                        else:
                            buf.append(line)

        except KeyboardInterrupt:
            print("\n[eventsource] Shutting down.")
            break
        except Exception as e:
            print(f"[eventsource] Error: {e}")
            print(f"[eventsource] Reconnecting in {backoff}s...")
            time.sleep(backoff)
            backoff = min(backoff * 2, 300)


def main():
    print("=== KumaNikki EventSource Listener ===")
    store = Store(config.STATE_DIR)
    listen(store)
