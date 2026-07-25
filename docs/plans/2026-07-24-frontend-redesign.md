# Frontend Redesign Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Reskin the KumaNikki dashboard from a light 6-tab layout to a dark, dense, desktop-optimized 3-tab layout (Dashboard, Wiki, Config). All existing functionality preserved. No backend changes.

**Architecture:** Single-file CSS/HTML/JS rewrite of `templates/dashboard.html`. All API endpoints remain identical. Existing tests in `tests/test_web.py` serve as regression tests -- they must pass after every task.

**Tech Stack:** Vanilla HTML, CSS, JavaScript. No new dependencies.

**Design doc:** `docs/plans/2026-07-24-frontend-redesign-design.md`

---

### Task 1: Dark theme CSS foundation

Replace all CSS in `templates/dashboard.html` with the dark color palette and denser spacing. This task only changes the `<style>` block -- no HTML or JS changes yet. The page will look broken (wrong tab names, wrong layout) but the color system will be in place.

**Files:**
- Modify: `templates/dashboard.html` (lines 7-162, the entire `<style>` block)

**Step 1: Replace the CSS**

Replace the full `<style>` block with dark theme equivalents. Key changes:

- Body: `background: #0f1117; color: #e2e5ed;`
- Cards/panels: `background: #1a1d27;` with `border: 1px solid #2d3140;`
- Tab bar: `background: #1a1d27;` with bottom border `#2d3140`
- Tab buttons: `color: #8b91a5;` inactive, `background: #3b82f6; color: #fff;` active
- Hover states: `background: #242836;`
- Tables: `background: #1a1d27;` headers `background: #242836;` borders `#2d3140`
- Inputs/selects: `background: #242836; border-color: #2d3140; color: #e2e5ed;`
- Content preview: `background: #242836; border-left-color: #3b82f6;`
- Code blocks in audit detail: `background: #0f1117;` (deepest layer)
- Wiki sidebar: `background: #1a1d27; border-right-color: #2d3140;`
- Wiki content card: `background: #1a1d27;`
- Wiki markdown: headings/text inherit `#e2e5ed`, links `#3b82f6`, code `background: #242836;`, blockquote border `#2d3140`
- Badges: keep existing accent colors but darken backgrounds slightly for dark theme contrast
- Reduce all padding/margins per design doc density specs
- Font sizes: body `0.82rem`, table cells `0.78rem`, tab labels `0.8rem`

New CSS to add:
- `.dashboard-split` -- flexbox container for two-panel dashboard layout: `display: flex; flex: 1; overflow: hidden;`
- `.dashboard-left` -- left panel: `flex: 0 0 55%; overflow-y: auto; padding: 12px; border-right: 1px solid #2d3140;`
- `.dashboard-right` -- right panel: `flex: 1; overflow-y: auto; padding: 12px;`
- `.config-layout` -- three-column flex for Config tab: `display: flex; flex: 1; overflow: hidden;`
- `.config-sidebar` -- prompt list: `width: 180px; min-width: 140px; background: #1a1d27; border-right: 1px solid #2d3140; overflow-y: auto; padding: 12px 0;`
- `.config-editor` -- center area: `flex: 1; overflow-y: auto; padding: 16px;`
- `.config-settings` -- right panel: `width: 240px; min-width: 200px; background: #1a1d27; border-left: 1px solid #2d3140; overflow-y: auto; padding: 16px;`
- `.prompt-item` -- list item styled like `.tree-file`: `padding: 6px 12px; cursor: pointer; font-size: 0.82rem; color: #8b91a5; border-radius: 4px;`
- `.prompt-item:hover` -- `background: #242836;`
- `.prompt-item.active` -- `background: #242836; color: #3b82f6; font-weight: 500;`
- `.action-badge` -- badge for unified action items list: `display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;`
- `.action-badge-review` -- `background: rgba(245, 158, 11, 0.15); color: #f59e0b;`
- `.action-badge-failed` -- `background: rgba(239, 68, 68, 0.15); color: #ef4444;`
- `.guidelines-pin` -- pinned guidelines link: `padding: 6px 12px; font-size: 0.82rem; color: #8b91a5; cursor: pointer; border-bottom: 1px solid #2d3140; margin-bottom: 4px;`
- `.guidelines-pin:hover` -- `color: #e2e5ed;`
- `.guidelines-pin.active` -- `color: #3b82f6; font-weight: 500;`

**Step 2: Run tests**

Run: `cd /Users/macminijh/projects/KumaNikki && .venv/bin/python -m pytest tests/test_web.py -v`

Expected: All tests pass (CSS-only changes don't affect API behavior).

**Step 3: Commit**

```bash
git add templates/dashboard.html
git commit -m "style: replace light theme CSS with dark mode foundation"
```

---

### Task 2: Restructure tab bar and tab content containers (HTML)

Change the tab bar from 6 tabs to 3 tabs (Dashboard, Wiki, Config). Update the HTML structure for each tab's content container. Remove the old Guidelines, Prompts, and Settings tab content containers and merge their content into the new layout.

**Files:**
- Modify: `templates/dashboard.html` (lines 164-270, the HTML body)

**Step 1: Replace the tab bar**

Replace the 6-button tab bar (lines 167-174) with:

```html
<div class="tab-bar">
  <button class="active" onclick="switchTab('dashboard')" id="tab-dashboard">Dashboard</button>
  <button onclick="switchTab('wiki')" id="tab-wiki">Wiki</button>
  <button onclick="switchTab('config')" id="tab-config">Config</button>
</div>
```

**Step 2: Replace the Review tab content with Dashboard tab**

Replace the `content-review` div (lines 177-189) with:

```html
<div class="tab-content active" id="content-dashboard">
  <div class="dashboard" id="review-dashboard" style="margin: 12px; border-radius: 10px;"></div>
  <div class="dashboard-split">
    <div class="dashboard-left">
      <h2 style="font-size: 1rem; margin-bottom: 10px; color: #e2e5ed;">Action Items</h2>
      <div id="action-items"></div>
      <div style="margin-top: 12px;">
        <button id="btn-upkeep" onclick="triggerUpkeep()" style="width:100%; padding:8px 14px; border:none; border-radius:6px; cursor:pointer; font-size:0.82rem; font-weight:500; background:#8b5cf6; color:#fff;">Run Upkeep</button>
      </div>
    </div>
    <div class="dashboard-right">
      <h2 style="font-size: 1rem; margin-bottom: 10px; color: #e2e5ed;">Events</h2>
      <div class="filters">
        <select id="f-action">
          <option value="">All actions</option>
          <option value="triage">Triage</option>
          <option value="wiki_write">Wiki Write</option>
          <option value="guidelines_update">Guidelines Update</option>
        </select>
        <select id="f-source">
          <option value="">All sources</option>
          <option value="batch">Batch</option>
          <option value="webhook">Webhook</option>
          <option value="user">User</option>
        </select>
        <button onclick="loadAuditEntries(0)">Filter</button>
        <button class="tz-toggle" id="tz-toggle" onclick="toggleTimezone()">UTC</button>
      </div>
      <div id="audit-table"></div>
      <div class="pagination" id="audit-pagination"></div>
    </div>
  </div>
</div>
```

**Step 3: Update Wiki tab content**

Replace the `content-wiki` div (lines 192-201) to add the pinned guidelines link:

```html
<div class="tab-content" id="content-wiki">
  <div class="wiki-layout">
    <div class="wiki-sidebar">
      <div class="guidelines-pin" id="guidelines-pin" onclick="loadGuidelinesInWiki()">Guidelines</div>
      <div class="tree" id="wiki-tree"></div>
    </div>
    <div class="wiki-content" id="wiki-file-content">
      <div class="empty">Select a file from the sidebar.</div>
    </div>
  </div>
</div>
```

**Step 4: Replace Events, Guidelines, Prompts, Settings tabs with Config tab**

Remove the `content-events`, `content-guidelines`, `content-prompts`, and `content-settings` divs (lines 204-270). Replace with:

```html
<div class="tab-content" id="content-config">
  <div class="config-layout">
    <div class="config-sidebar">
      <h3 style="font-size: 0.82rem; color: #8b91a5; padding: 0 12px 8px; text-transform: uppercase; letter-spacing: 0.5px;">Prompts</h3>
      <div id="prompt-list"></div>
    </div>
    <div class="config-editor">
      <h2 id="prompt-header" style="font-size: 1rem; margin-bottom: 10px; color: #e2e5ed;">Select a prompt</h2>
      <textarea class="prompt-textarea" id="prompt-editor" placeholder="Select a prompt to edit..."></textarea>
      <div style="margin-top: 8px; display: flex; gap: 8px; align-items: center;">
        <button onclick="savePrompt()" style="padding:6px 14px; border:none; border-radius:6px; cursor:pointer; font-size:0.82rem; font-weight:500; background:#3b82f6; color:#fff;">Save</button>
        <span id="prompt-msg" style="font-size:0.78rem"></span>
      </div>
    </div>
    <div class="config-settings">
      <h3 style="font-size: 0.82rem; color: #8b91a5; margin-bottom: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Settings</h3>
      <div class="card">
        <label style="display:block; margin-bottom: 8px;">
          <span style="font-size: 0.78rem; color: #8b91a5; display: block; margin-bottom: 4px;">Triage Confidence Threshold</span>
          <input type="number" id="settings-triage" min="0" max="1" step="0.05" style="width:100%; padding:6px 8px; border:1px solid #2d3140; border-radius:6px; font-size:0.82rem; background:#242836; color:#e2e5ed;">
        </label>
        <button onclick="saveSettings()" style="padding:6px 14px; border:none; border-radius:6px; cursor:pointer; font-size:0.82rem; font-weight:500; background:#3b82f6; color:#fff;">Save</button>
        <div id="settings-msg" style="font-size:0.78rem;color:#22c55e;margin-top:8px"></div>
      </div>
    </div>
  </div>
</div>
```

**Step 5: Run tests**

Run: `cd /Users/macminijh/projects/KumaNikki && .venv/bin/python -m pytest tests/test_web.py -v`

Expected: All tests pass.

**Step 6: Commit**

```bash
git add templates/dashboard.html
git commit -m "refactor: restructure HTML from 6 tabs to 3 (Dashboard, Wiki, Config)"
```

---

### Task 3: Update JavaScript for new tab and layout structure

Rewrite the JavaScript to match the new 3-tab layout. Key changes: new `switchTab` logic for 3 tabs, unified action items loader (merging `loadPending` + `loadFailed`), guidelines loading in wiki sidebar, prompt list rendering (replaces dropdown), and loading data for the dashboard on init.

**Files:**
- Modify: `templates/dashboard.html` (the entire `<script>` block)

**Step 1: Replace the script block**

Replace the full `<script>` block with the updated JS. Key function changes:

**Global state** -- change `activeTab` default to `'dashboard'`, remove `reviewSubTab`:

```javascript
let activeTab = 'dashboard';
let pollTimer = null;
```

**`switchTab(tab)`** -- update to handle 3 tabs: `dashboard`, `wiki`, `config`. On dashboard: call `loadStats()`, `loadActionItems()`, `loadAuditEntries(0)`. On wiki: call `loadWikiTree()`. On config: call `loadPromptList()`, `loadSettingsValues()`.

**Remove:** `showReviewSubTab()` function entirely.

**New `loadActionItems()` function** -- replaces both `loadPending()` and `loadFailed()`. Fetches both `/api/reviews` and `/api/events?status=failed&limit=100` in parallel. Renders into the single `#action-items` container. Review items get an amber "Review" badge, failed items get a red "Failed" badge. If both lists are empty, show "No action items." Each review card keeps the same approve/reject buttons. Each failed card keeps the retry button.

```javascript
async function loadActionItems() {
  const [reviewsResp, failedResp] = await Promise.all([
    fetch('/api/reviews'),
    fetch('/api/events?status=failed&limit=100')
  ]);
  const reviews = await reviewsResp.json();
  const failed = await failedResp.json();
  const container = document.getElementById('action-items');

  if (!reviews.length && !failed.length) {
    container.innerHTML = '<div class="empty">No action items.</div>';
    return;
  }

  let html = '';

  // Render reviews first
  reviews.forEach(item => {
    const content = typeof item.content === 'string' ? JSON.parse(item.content) : item.content;
    const contentStr = JSON.stringify(content, null, 2);
    html += `
    <div class="card" id="card-${item.id}">
      <span class="action-badge action-badge-review">Review</span>
      <div class="source">${esc(item.sender||'')} &mdash; ${esc(item.msg_date||'')} &mdash; ${esc(item.subject||'')}</div>
      <div class="content-preview">${esc(contentStr)}</div>
      <input type="text" id="note-${item.id}" class="review-note" placeholder="Notes (optional)">
      <div class="actions">
        <button class="btn-approve" onclick="doReviewAction(${item.id},'approve')">Approve</button>
        <button class="btn-reject" onclick="doReviewAction(${item.id},'reject')">Reject</button>
      </div>
    </div>`;
  });

  // Render failed events
  failed.forEach(event => {
    const payload = typeof event.payload === 'string' ? JSON.parse(event.payload) : event.payload;
    const payloadStr = JSON.stringify(payload, null, 2);
    html += `
    <div class="card" id="failed-card-${event.id}">
      <span class="action-badge action-badge-failed">Failed</span>
      <div class="source">Event #${event.id} &mdash; <span class="event-id">${esc(event.type)}</span></div>
      <div class="error-msg"><strong>Error:</strong> ${esc(event.error || 'Unknown error')}</div>
      <div class="content-preview" style="max-height: 200px; overflow-y: auto;">${esc(payloadStr)}</div>
      <div class="actions">
        <button class="btn-approve" onclick="retryEvent(${event.id})">Retry</button>
      </div>
    </div>`;
  });

  container.innerHTML = html;
}
```

**Update `doReviewAction()`** -- after action, call `loadActionItems()` instead of `loadPending()`:

```javascript
async function doReviewAction(id, action) {
  const note = document.getElementById('note-' + id).value.trim();
  let body = {action};
  if (note) body.note = note;
  await fetch('/api/reviews/' + id, {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body)});
  document.getElementById('card-' + id).classList.add('done');
  loadStats();
  setTimeout(loadActionItems, 500);
}
```

**Update `retryEvent()`** -- call `loadActionItems()` instead of `showReviewSubTab('failed')`:

```javascript
// In retryEvent(), replace:
//   setTimeout(() => showReviewSubTab('failed'), 1000);
// with:
setTimeout(loadActionItems, 1000);
```

**New `loadGuidelinesInWiki()` function** -- loads guidelines via `/api/guidelines` endpoint and renders in the wiki content area. Highlights the pinned guidelines link and deselects any active tree file:

```javascript
async function loadGuidelinesInWiki() {
  try {
    const resp = await fetch('/api/guidelines');
    const data = await resp.json();
    document.getElementById('wiki-file-content').innerHTML =
      '<div class="content-card"><div class="file-path">EMAIL_APPROVAL_GUIDELINES.md</div><div class="md">' + data.html + '</div></div>';
    if (wikiActiveEl) { wikiActiveEl.classList.remove('active'); wikiActiveEl = null; }
    document.getElementById('guidelines-pin').classList.add('active');
  } catch (err) {
    document.getElementById('wiki-file-content').innerHTML = '<div class="empty">Failed to load guidelines.</div>';
  }
}
```

**Update `clickWikiFile()`** -- deselect guidelines pin when a tree file is clicked:

```javascript
function clickWikiFile(el) {
  const path = el.dataset.path;
  loadWikiFile(path);
  if (wikiActiveEl) wikiActiveEl.classList.remove('active');
  el.classList.add('active');
  wikiActiveEl = el;
  document.getElementById('guidelines-pin').classList.remove('active');
}
```

**New `loadPromptList()` function** -- replaces dropdown-based prompt loading. Renders a list of clickable items in `#prompt-list`:

```javascript
let promptListLoaded = false;
let activePromptEl = null;

async function loadPromptList() {
  if (promptListLoaded) return;
  try {
    const resp = await fetch('/api/prompts');
    const names = await resp.json();
    const container = document.getElementById('prompt-list');
    container.innerHTML = names.map(name =>
      `<div class="prompt-item" data-name="${esc(name)}" onclick="clickPrompt(this)">${esc(name)}</div>`
    ).join('');
    promptListLoaded = true;
  } catch (err) {
    console.warn('Failed to load prompts:', err);
  }
}

function clickPrompt(el) {
  const name = el.dataset.name;
  if (activePromptEl) activePromptEl.classList.remove('active');
  el.classList.add('active');
  activePromptEl = el;
  document.getElementById('prompt-header').textContent = name;
  loadPromptByName(name);
}

async function loadPromptByName(name) {
  const editor = document.getElementById('prompt-editor');
  const msg = document.getElementById('prompt-msg');
  msg.textContent = '';
  try {
    const resp = await fetch('/api/prompts/' + encodeURIComponent(name));
    const data = await resp.json();
    editor.value = data.content;
    editor.dataset.currentName = name;
  } catch (err) {
    editor.value = '';
    msg.textContent = 'Failed to load prompt.';
    msg.style.color = '#ef4444';
  }
}
```

**Update `savePrompt()`** -- read name from `editor.dataset.currentName` instead of dropdown:

```javascript
async function savePrompt() {
  const editor = document.getElementById('prompt-editor');
  const name = editor.dataset.currentName;
  const content = editor.value;
  const msg = document.getElementById('prompt-msg');
  if (!name) { msg.textContent = 'Select a prompt first.'; msg.style.color = '#ef4444'; return; }
  try {
    const resp = await fetch('/api/prompts/' + encodeURIComponent(name), {
      method: 'PUT',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content}),
    });
    if (resp.ok) {
      msg.textContent = 'Saved.';
      msg.style.color = '#22c55e';
    } else {
      msg.textContent = 'Failed to save.';
      msg.style.color = '#ef4444';
    }
  } catch (err) {
    msg.textContent = 'Error saving.';
    msg.style.color = '#ef4444';
  }
  setTimeout(() => { msg.textContent = ''; }, 3000);
}
```

**Remove:** old `loadPromptList()` (dropdown version), `loadPrompt()`, `showReviewSubTab()`, `loadPending()`, `loadFailed()` functions. Remove the `guidelinesLoaded` variable and `loadGuidelines()` function.

**Update initial load** -- replace `loadStats(); loadPending();` with:

```javascript
loadStats();
loadActionItems();
loadAuditEntries(0);
```

**Step 2: Run tests**

Run: `cd /Users/macminijh/projects/KumaNikki && .venv/bin/python -m pytest tests/test_web.py -v`

Expected: All tests pass.

**Step 3: Commit**

```bash
git add templates/dashboard.html
git commit -m "refactor: update JS for 3-tab layout with unified action items and prompt list"
```

---

### Task 4: Visual polish and manual verification

Fine-tune spacing, borders, hover effects, and transitions. Then start the dev server and verify all functionality works.

**Files:**
- Modify: `templates/dashboard.html` (CSS tweaks only)

**Step 1: CSS adjustments**

Review and tweak:
- Stats row grid should handle 7 items in one row: `grid-template-columns: repeat(7, 1fr);`
- Ensure `.empty` state text uses `color: #4a4f5e;` for dark theme
- Tab bar bottom border: `border-bottom: 1px solid #2d3140;`
- Add subtle transitions: `transition: background 0.15s, color 0.15s;` on interactive elements
- Ensure filter selects and inputs have dark theme styling
- Review note input dark styling: `background: #242836; border-color: #2d3140; color: #e2e5ed;`
- Prompt textarea dark styling: `background: #242836; border-color: #2d3140; color: #e2e5ed;`
- Scrollbar styling for dark theme (webkit): `::-webkit-scrollbar` track `#1a1d27`, thumb `#2d3140`

**Step 2: Run tests**

Run: `cd /Users/macminijh/projects/KumaNikki && .venv/bin/python -m pytest tests/test_web.py -v`

Expected: All tests pass.

**Step 3: Manual verification**

Start: `cd /Users/macminijh/projects/KumaNikki && .venv/bin/kumanikki serve`

Verify in browser at `http://localhost:8788`:

1. **Dashboard tab:**
   - Stats bar shows 7 metrics in one row
   - Left panel shows unified action items (reviews and/or failed events with badges)
   - Right panel shows filterable events table
   - Run Upkeep button works
   - Approve/reject buttons work
   - Retry button works on failed events
   - Both panels scroll independently
   - Stats auto-refresh every 10s

2. **Wiki tab:**
   - Guidelines link pinned at top of sidebar
   - Clicking Guidelines loads the guidelines content
   - Tree files load and display correctly
   - Clicking a tree file deselects guidelines
   - Dark theme applied to markdown rendering

3. **Config tab:**
   - Prompt list in left sidebar shows all prompt names
   - Clicking a prompt loads it into the editor
   - Save button saves changes
   - Settings panel shows triage threshold
   - Settings save works

4. **Cross-tab:**
   - Tab switching works between all 3 tabs
   - No console errors
   - Dark theme consistent across all views

**Step 4: Commit**

```bash
git add templates/dashboard.html
git commit -m "style: visual polish and dark theme refinements"
```
