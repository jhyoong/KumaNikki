# sync.py
from datetime import datetime, timedelta, timezone

import httpx

import config
import jmap
import normalize


def fetch_and_store_batch(store, client, account_id, api_url, auth, email_ids):
    fetched_count = 0
    ingested_ids = []
    batch_size = 50
    for i in range(0, len(email_ids), batch_size):
        batch = email_ids[i : i + batch_size]
        get_req = jmap.build_get_request(account_id, batch)
        resp = client.post(api_url, json=get_req, auth=auth)
        if resp.status_code != 200:
            print(f"[FAIL] Email/get returned HTTP {resp.status_code}")
            continue

        emails, state = jmap.extract_emails(resp.json())

        for email_data in emails:
            msg_id = email_data["id"]
            if store.msg_exists(msg_id):
                ingested_ids.append(msg_id)
                continue

            body = normalize.normalize_email(email_data)
            bhash = normalize.body_hash(body)

            if store.hash_exists(bhash):
                ingested_ids.append(msg_id)
                continue

            sender = ""
            from_list = email_data.get("from", [])
            if from_list:
                sender = from_list[0].get("email", "")

            message_id = ""
            msg_id_list = email_data.get("messageId", [])
            if msg_id_list:
                message_id = msg_id_list[0]

            store.insert_message({
                "msg_id": msg_id,
                "message_id": message_id,
                "date": email_data.get("receivedAt", ""),
                "sender": sender,
                "subject": email_data.get("subject", ""),
                "body_text": body,
                "body_hash": bhash,
            })
            fetched_count += 1
            ingested_ids.append(msg_id)

        if state:
            store.set_state("jmap_state", state)

    return fetched_count, ingested_ids


def mark_seen(client, account_id, api_url, auth, ids):
    batch_size = 50
    marked = 0
    for i in range(0, len(ids), batch_size):
        batch = ids[i : i + batch_size]
        req = jmap.build_mark_seen_request(account_id, batch)
        resp = client.post(api_url, json=req, auth=auth)
        if resp.status_code == 200:
            marked += len(batch)
        else:
            print(f"[WARN] Email/set mark-seen returned HTTP {resp.status_code}")
    return marked


def sync_emails(store, client, account_id, api_url, auth):
    stored_state = store.get_state("jmap_state")

    if stored_state:
        changes_req = jmap.build_changes_request(account_id, stored_state)
        resp = client.post(api_url, json=changes_req, auth=auth)
        if resp.status_code != 200:
            print(f"[FAIL] Email/changes returned HTTP {resp.status_code}")
            return 0
        changes_data = resp.json()
        change_result = changes_data["methodResponses"][0][1]
        new_ids = change_result.get("created", []) + change_result.get("updated", [])
        new_state = change_result.get("newState", stored_state)

        if not new_ids:
            store.set_state("jmap_state", new_state)
            return 0

        email_ids = new_ids
    else:
        since = datetime.now(timezone.utc) - timedelta(days=30)
        since_str = since.strftime("%Y-%m-%dT%H:%M:%SZ")

        all_ids = []
        position = 0
        batch_size = 50
        while True:
            query_req = jmap.build_query_request(account_id, since_str, batch_size)
            query_req["methodCalls"][0][1]["position"] = position
            resp = client.post(api_url, json=query_req, auth=auth)
            if resp.status_code != 200:
                print(f"[FAIL] Email/query returned HTTP {resp.status_code}")
                return 0
            ids = jmap.extract_email_ids(resp.json())
            if not ids:
                break
            all_ids.extend(ids)
            if len(ids) < batch_size:
                break
            position += batch_size

        email_ids = all_ids

    fetched_count, ingested_ids = fetch_and_store_batch(store, client, account_id, api_url, auth, email_ids)

    if config.MARK_READ_AFTER_SYNC and ingested_ids:
        mark_seen(client, account_id, api_url, auth, ingested_ids)

    store.set_state("last_sync", datetime.now(timezone.utc).isoformat())
    return fetched_count


def create_events_for_new_messages(store, source="batch"):
    msg_ids = store.messages_without_events()
    for msg_id in msg_ids:
        store.insert_event("email_received", {"msg_id": msg_id}, source=source)
    return len(msg_ids)


def sync_and_create_events(store, source="batch"):
    jmap.patch_dns(config.STALWART_URL)

    with httpx.Client(follow_redirects=True, verify=False, timeout=30) as client:
        session = jmap.get_session(
            client, config.STALWART_URL,
            config.STALWART_USERNAME, config.STALWART_PASSWORD,
        )
        if not session:
            raise RuntimeError("Could not authenticate with Stalwart")

        accounts = session.get("accounts", {})
        account_id = next(iter(accounts))
        api_url = session["apiUrl"]
        auth = (config.STALWART_USERNAME, config.STALWART_PASSWORD)

        fetched = sync_emails(store, client, account_id, api_url, auth)

    events_created = create_events_for_new_messages(store, source=source)
    return {"fetched": fetched, "events_created": events_created}
