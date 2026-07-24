# Rename Audit Tab + Add Manual Upkeep Button — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Rename the "Audit" tab to "Events" in the dashboard UI, and add a "Run Upkeep" button to the Review tab that triggers wiki upkeep via a new API endpoint.

**Architecture:** Two independent changes to the web layer. The audit-to-events rename is purely cosmetic (HTML/JS only, API routes unchanged). The upkeep button adds a new `POST /api/upkeep` endpoint that inserts a `wiki_upkeep` event and triggers the existing pipeline in a background thread.

**Tech Stack:** FastAPI, vanilla JS, HTML, pytest with FastAPI TestClient

---

### Task 1: Add `POST /api/upkeep` endpoint

**Files:**
- Modify: `tests/test_web.py` (add test)
- Modify: `web.py:165` (add endpoint inside `create_app`)

**Step 1: Write the failing test**

Add to `tests/test_web.py`:

```python
def test_api_upkeep_trigger(tmp_path):
    store = _setup_store(tmp_path)
    import web
    app = web.create_app(store, wiki_path=str(tmp_path / "wiki"))
    client = TestClient(app)
    resp = client.post("/api/upkeep")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    events = store.get_events_by_status("pending")
    assert any(e["type"] == "wiki_upkeep" for e in events)
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_web.py::test_api_upkeep_trigger -v`
Expected: FAIL (404, route not found)

**Step 3: Write minimal implementation**

Add this endpoint in `web.py` inside `create_app`, after the `retry_event` endpoint (around line 163):

```python
    @app.post("/api/upkeep")
    def trigger_upkeep():
        s = get_store()
        s.insert_event("wiki_upkeep", {}, source="manual")
        threading.Thread(target=trigger_pipeline, args=(app,), daemon=True).start()
        return {"status": "ok"}
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_web.py::test_api_upkeep_trigger -v`
Expected: PASS

**Step 5: Run full test suite**

Run: `uv run pytest tests/ -v`
Expected: All tests PASS

**Step 6: Commit**

```bash
git add web.py tests/test_web.py
git commit -m "feat: add POST /api/upkeep endpoint for manual wiki upkeep"
```

---

### Task 2: Rename Audit tab to Events in dashboard HTML

**Files:**
- Modify: `templates/dashboard.html`

This is a UI-only change with no backend test needed. The API endpoint stays `/api/audit`.

**Step 1: Update the tab bar button**

In `templates/dashboard.html`, change line 170:

```html
<!-- FROM -->
<button onclick="switchTab('audit')" id="tab-audit">Audit</button>

<!-- TO -->
<button onclick="switchTab('events')" id="tab-events">Events</button>
```

**Step 2: Update the tab content container**

Change the container div id and heading (lines 203-205):

```html
<!-- FROM -->
<div class="tab-content" id="content-audit">
  <div class="centered wide">
    <h1>Audit Log</h1>

<!-- TO -->
<div class="tab-content" id="content-events">
  <div class="centered wide">
    <h1>Events</h1>
```

**Step 3: Update JS tab switching**

In the `switchTab` function (around line 303), change the audit case:

```javascript
// FROM
} else if (tab === 'audit') {
    loadAuditEntries(0);

// TO
} else if (tab === 'events') {
    loadAuditEntries(0);
```

**Step 4: Run tests to check for regressions**

Run: `uv run pytest tests/ -v`
Expected: All tests PASS (no backend changes, only HTML)

**Step 5: Commit**

```bash
git add templates/dashboard.html
git commit -m "feat: rename Audit tab to Events in dashboard UI"
```

---

### Task 3: Add "Run Upkeep" button to Review tab

**Files:**
- Modify: `templates/dashboard.html`

**Step 1: Add the button below the stats dashboard**

In `templates/dashboard.html`, after the stats dashboard div (line 180), add the upkeep button:

```html
    <div class="dashboard" id="review-dashboard"></div>
    <div style="margin-bottom: 12px; display: flex; gap: 8px; align-items: center;">
      <button class="sub-tab-btn active" id="sub-tab-reviews" onclick="showReviewSubTab('reviews')">Pending Reviews</button>
      <button class="sub-tab-btn" id="sub-tab-failed" onclick="showReviewSubTab('failed')">Failed Events</button>
      <button id="btn-upkeep" onclick="triggerUpkeep()" style="margin-left:auto; padding:6px 14px; border:none; border-radius:6px; cursor:pointer; font-size:0.85rem; font-weight:500; background:#8b5cf6; color:#fff;">Run Upkeep</button>
    </div>
```

This replaces the existing sub-tab button div (lines 181-184). The upkeep button is pushed to the right with `margin-left:auto`.

**Step 2: Add the JS function**

Add before the `/* ========== Initial load ==========*/` comment:

```javascript
/* ========== UPKEEP ========== */
async function triggerUpkeep() {
  const btn = document.getElementById('btn-upkeep');
  btn.disabled = true;
  btn.textContent = 'Running...';
  try {
    const resp = await fetch('/api/upkeep', {method: 'POST'});
    if (!resp.ok) {
      const err = await resp.json();
      alert('Failed to trigger upkeep: ' + (err.detail || 'Unknown error'));
    }
  } catch (err) {
    alert('Error triggering upkeep: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run Upkeep';
  }
  loadStats();
}
```

**Step 3: Run tests to check for regressions**

Run: `uv run pytest tests/ -v`
Expected: All tests PASS

**Step 4: Commit**

```bash
git add templates/dashboard.html
git commit -m "feat: add Run Upkeep button to Review tab"
```

---

### Task 4: Manual verification

**Step 1: Start the dev server**

Run: `.venv/bin/kumanikki serve`

**Step 2: Verify in browser at http://localhost:8788**

Check:
- Tab bar shows "Events" instead of "Audit"
- Clicking "Events" tab loads the audit log table with filters
- Review tab shows "Run Upkeep" button aligned right of the sub-tab buttons
- Clicking "Run Upkeep" shows "Running..." state, then reverts to "Run Upkeep"
- Stats refresh after upkeep completes

**Step 3: Stop the dev server**
