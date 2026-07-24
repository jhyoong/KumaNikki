# Rename Audit Tab + Add Manual Upkeep Button

## Changes

### 1. Rename Audit tab to Events

UI-only rename. Change the tab button label from "Audit" to "Events" and the page heading from "Audit Log" to "Events". Update HTML IDs and JS references to use `events` instead of `audit`. API endpoints (`/api/audit`) stay unchanged.

### 2. Add "Run Upkeep" button to Review tab

Add a button below the stats dashboard in the Review tab. On click, it calls `POST /api/upkeep`, which inserts a `wiki_upkeep` event and triggers the pipeline in a background thread. The button shows "Running..." and disables itself while the request is in flight.

The backend already has this pattern: `cmd_upkeep` in `cli.py` does `store.insert_event("wiki_upkeep", {}, source="manual")` followed by `event_loop.run_loop(store)`. The new endpoint reuses the same `trigger_pipeline` function that `retry_event` and `decide_review` already use.

## Files to change

- `web.py`: Add `POST /api/upkeep` endpoint
- `templates/dashboard.html`: Rename audit tab label/heading/IDs, add upkeep button in review tab, add JS function
