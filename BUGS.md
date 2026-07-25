# Known Issues and Fixes

## 1. EventSource Pipeline Trigger Bug

**Status**: Fixed in `webhook.py` (July 24, 2026)

**File**: `webhook.py` (lines 75-84)

**Description**: The EventSource listener was incorrectly checking for email changes. It was iterating over the values of the `changed` dictionary and checking if `"Email"` was contained within those values, when it should check if `"Email"` is a **key** in the dictionary.

**Before** (broken):
```python
changed = data.get("changed", {})
for types in changed.values():
    if "Email" in types:  # Wrong - checking if "Email" is in a list value
        print("[eventsource] Email state changed, triggering pipeline")
        threading.Thread(
            target=_trigger_pipeline,
            args=(store,),
            daemon=True,
        ).start()
        break
```

**After** (fixed):
```python
changed = data.get("changed", {})
if "Email" in changed:  # Correct - checking if "Email" is a key
    print("[eventsource] Email state changed, triggering pipeline")
    threading.Thread(
        target=_trigger_pipeline,
        args=(store,),
        daemon=True,
    ).start()
```

**Root Cause**: JMAP EventSource sends a structure like:
```json
{
  "changed": {
    "Email": ["email-id-1", "email-id-2"],
    "Contact": ["contact-id-1"]
  }
}
```

The original code was checking if `"Email"` was a substring in the list values, but it should check if `"Email"` is a key in the `changed` object.

---

## 2. EventSource URL Mismatch (Local Stalwart Instance)

**Status**: Resolved (no longer applicable -- EventSource replaced by periodic polling)

**File**: `webhook.py` (around line 54)

**Description**: When running Stalwart locally, the JMAP session returns external URLs (`https://mail.archive.yoongjiahui.com/jmap/`) even though the connection is made to localhost. The `patch_dns()` function redirects the hostname to `127.0.0.1`, but the SSL certificate for the external domain doesn't match, causing connection issues.

**Symptoms**:
- JMAP API calls work (with `verify=False`)
- EventSource connection succeeds (HTTP 200)
- EventSource times out waiting for events

**Test Results**:
```
✅ JMAP session works (with verify=False)
✅ EventSource connection succeeds (HTTP 200)
❌ EventSource times out waiting for events
```

**Recommended Fix**: Override the URLs returned by Stalwart's session to use `127.0.0.1`:

```python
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

                # Override URLs to use localhost
                # Stalwart returns external URLs even for local instances
                session["apiUrl"] = session["apiUrl"].replace(
                    "mail.archive.yoongjiahui.com", "127.0.0.1"
                )
                session["eventSourceUrl"] = session["eventSourceUrl"].replace(
                    "mail.archive.yoongjiahui.com", "127.0.0.1"
                )

                es_url = session["eventSourceUrl"]
                es_url = es_url.replace("{types}", "Email")
                es_url = es_url.replace("{closeafter}", "no")
                es_url = es_url.replace("{ping}", "60")
                
                # ... rest of the code
```

**Alternative**: Configure Stalwart's `config.toml` to use `http://127.0.0.1` as the base URL for a local-only instance.

---

## 3. Stalwart EventSource Not Sending Events

**Status**: Resolved (EventSource replaced by periodic polling)

**Description**: Even with proper URL configuration, the EventSource endpoint may not send any events. This could be due to:

1. **Stalwart push notifications not configured** - Stalwart may require explicit push configuration
2. **Event timing** - Events may only be sent for emails that arrived *after* the EventSource connection started
3. **Missing push subscription** - Some JMAP servers require explicit push subscription setup

**Symptoms**:
- EventSource connection succeeds (HTTP 200)
- No events received over extended periods
- Manual sync (`sync_and_create_events()`) works correctly

**Workaround**: Run periodic manual syncs as a fallback:
```python
# In a scheduled task or cron job
python3 -c "
import config
import sync
from store import Store
store = Store(config.STATE_DIR)
result = sync.sync_and_create_events(store, source='scheduled')
print(f'Synced {result[\"fetched\"]} emails, created {result[\"events_created\"]} events')
"
```

**Investigation Steps**:
1. Check Stalwart logs for push notification activity
2. Verify Stalwart's `config.toml` has push notifications enabled
3. Test with a fresh email sent after EventSource connection starts
4. Consider implementing a hybrid approach (EventSource + periodic polling)

---

## 4. Manual Sync Verification

**Status**: Working ✅

**Description**: Manual synchronization works correctly and can be used to verify the pipeline is functioning.

**Test Command**:
```bash
source .venv/bin/activate && python3 -c "
import config
import sync
from store import Store

store = Store(config.STATE_DIR)
result = sync.sync_and_create_events(store, source='manual-test')
print(f'Sync result: {result}')
"
```

**Expected Output**:
```
Sync result: {'fetched': N, 'events_created': N}
```

**Event Processing**:
```bash
source .venv/bin/activate && python3 -c "
import config
from store import Store
import event_loop

store = Store(config.STATE_DIR)
count = 0
while event_loop.process_next_event(store):
    count += 1
print(f'Processed {count} events')
"
```

---

## Quick Reference

| Issue | Status | File | Line(s) |
|-------|--------|------|---------|
| EventSource Email check | Fixed | `webhook.py` | 75-84 |
| URL mismatch | Resolved | `webhook.py` | 54+ |
| EventSource not sending | Resolved | Stalwart config | N/A |
| Manual sync | Working | `sync.py` | N/A |

---

## Related Files

- `webhook.py` - EventSource listener
- `sync.py` - Manual sync and event creation
- `event_loop.py` - Event processing pipeline
- `store.py` - SQLite database operations
- `jmap.py` - JMAP API client
- `config.py` - Configuration and environment variables
