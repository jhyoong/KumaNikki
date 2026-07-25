# Frontend Redesign: Dark Mode Dense Dashboard

## Goal

Revamp the KumaNikki web UI from a light, functional layout with 6 tabs into a dark, dense, desktop-optimized dashboard with 3 tabs. All existing functionality is preserved. No backend API changes required.

## Approach

CSS-only reskin of the existing single-file `dashboard.html`. Same vanilla CSS and JS, no new dependencies. Restructure tabs and layout via HTML/CSS changes; update JS tab-switching and data-loading logic to match new structure.

## Color Palette

| Layer              | Color     | Usage                              |
|--------------------|-----------|------------------------------------|
| Body background    | `#0f1117` | Page background                    |
| Card / panel       | `#1a1d27` | Cards, sidebars, table backgrounds |
| Elevated surface   | `#242836` | Hover states, active items         |
| Border             | `#2d3140` | Dividers, card borders             |
| Primary text       | `#e2e5ed` | Body text, headings                |
| Secondary text     | `#8b91a5` | Labels, timestamps, hints          |
| Disabled text      | `#4a4f5e` | Inactive elements                  |
| Accent (blue)      | `#3b82f6` | Primary actions, active tab        |
| Success (green)    | `#22c55e` | Approve buttons, success messages  |
| Danger (red)       | `#ef4444` | Reject buttons, error badges       |
| Warning (amber)    | `#f59e0b` | Triage badges, pending reviews     |
| Purple             | `#8b5cf6` | Upkeep button, upkeep badges       |

## Typography and Density

- System font stack (unchanged)
- Body text: `0.82rem` (reduced from default)
- Table cells: `0.78rem`
- Tab labels: `0.8rem`
- Card padding: `12px` (down from `16px`)
- Table row padding: `6px 8px` (down from `8px 10px`)
- Card gap: `10px` (down from `14px`)

## Tab Structure

### Before (6 tabs)
Review | Wiki | Events | Guidelines | Prompts | Settings

### After (3 tabs)
Dashboard | Wiki | Config

## Tab 1: Dashboard

Two-panel split layout, full viewport height below tab bar.

```
+-------------------------------------------------------+
| [ Dashboard ]  [ Wiki ]  [ Config ]                   |
+-------------------------------------------------------+
| Stats bar (full width, 7 metrics in one row)          |
+----------------------------+--------------------------+
| Action Items (~55%)        | Events (~45%)            |
|                            |                          |
| [badge: review] card      | Filters row              |
| [badge: failed] card      | Events table             |
| ...                        | (expandable detail rows) |
|                            | Pagination               |
| [Run Upkeep] (bottom)      |                          |
+----------------------------+--------------------------+
```

### Left panel: Action Items
- Unified scrollable list containing both pending reviews and failed events
- Each item distinguished by a color-coded badge:
  - "Review" badge (amber) for pending reviews
  - "Failed" badge (red) for failed events
- Review cards: sender, subject, content preview, notes input, approve/reject buttons
- Failed event cards: event type, error message, retry button
- "Run Upkeep" button at bottom of panel
- No sub-tab toggle needed

### Right panel: Events
- Stats bar at top (7 metrics: Messages, Pending, Processing, Triaged, Written, Failed, Reviews)
- Full filterable events table below (action filter, source filter, timezone toggle)
- Expandable detail rows with prompt/output
- Pagination controls at bottom
- Stats poll every 10 seconds

Both panels scroll independently.

## Tab 2: Wiki

Same sidebar + content layout as current, with dark theme applied.

```
+----------+-----------------------------------+
| Sidebar  | Content viewer                    |
|          |                                   |
| GUIDELINES (pinned, with divider below)      |
| --------                                     |
| people/  | (rendered markdown)               |
|   ...    |                                   |
| topics/  |                                   |
|   ...    |                                   |
+----------+-----------------------------------+
```

### Changes from current
- Dark theme applied to sidebar, content area, markdown rendering, code blocks
- `EMAIL_APPROVAL_GUIDELINES.md` pinned at the top of the sidebar tree as a special entry labeled "Guidelines", separated from the rest of the tree by a thin divider
- Eliminates the standalone Guidelines tab
- Same tree collapse/expand behavior and file loading

## Tab 3: Config

Three-column layout.

```
+------------+-------------------------+-------------------+
| Prompts    | Editor                  | Settings          |
| (list)     |                         |                   |
| triage     | [prompt name header]    | Triage Threshold  |
| wiki_write | +---------------------+ | [0.9        ]     |
| guidelines | | textarea            | |                   |
| upkeep     | |                     | | [Save]            |
|            | +---------------------+ |                   |
|            | [Save]                  |                   |
+------------+-------------------------+-------------------+
```

### Left list (~15%)
- Vertical list of prompt template names
- Styled like wiki tree file entries (click to select, active item highlighted)
- Replaces the dropdown selector

### Center editor (~55%)
- Selected prompt name displayed as header
- Textarea with prompt content
- Save button below

### Right sidebar (~30%)
- Settings panel containing triage confidence threshold input
- Save button
- Compact card styling

## What Is NOT Changing

- Backend API endpoints (all remain identical)
- File structure (single `dashboard.html` file)
- JavaScript data-fetching logic (same fetch calls, same polling)
- Wiki tree rendering logic
- Review/retry/upkeep action handlers
- No new dependencies
