# Personal LLM Wiki — Implementation Plan

A local pipeline that ingests email from your Stalwart server, extracts durable facts using your local OpenAI-compatible LLM, and compiles them into a markdown wiki (Karpathy LLM Wiki pattern) that any LLM can later use to answer personalized questions.

---

## 1. Goals and design principles

- **Local-only.** Every component runs on your LAN (Mac mini + local LLM API). No cloud calls, no telemetry.
- **Compile once, query many.** Knowledge is distilled at ingest time into stable wiki pages, not re-derived per query (LLM Wiki pattern, not classic RAG).
- **Provenance for everything.** Every fact in the wiki traces back to a source email (message ID + date). No unsourced claims.
- **Human-gated at the start.** All extracted facts pass through your approval initially; a confidence threshold lets you progressively automate.
- **Source-agnostic pipeline.** Email is just the first adapter. SMS, calendar, and other sources plug into the same normalize → extract → review → compile flow.

Recommended language: **Python 3.12+**. Best ecosystem fit — mature `email` parsing stdlib, simple HTTP for JMAP, the `openai` client works against any OpenAI-compatible endpoint, SQLite built in, and `launchd` schedules it natively on macOS. Nothing here needs the performance of Rust/Go; iteration speed matters more.

---

## 2. Architecture overview

```
┌─────────────────────────────────────────────────────────┐
│ Mac mini                                                │
│                                                         │
│  Stalwart (JMAP over HTTP) ──► [1] Sync worker          │
│                                     │  Email/changes    │
│                                     ▼                   │
│                                SQLite state DB          │
│                                (msgs, state token,      │
│                                 dedupe, decisions)      │
│                                     │                   │
│                                     ▼                   │
│                              [2] Filter & triage        │
│                              rules + cheap LLM pass     │
│                                     │                   │
│                                     ▼                   │
│                              [3] Extractor              │
│                              local LLM API,             │
│                              structured JSON out        │
│                                     │                   │
│                                     ▼                   │
│                              [4] Review queue           │
│                              CLI / tiny web UI          │
│                                     │ (you approve)     │
│                                     ▼                   │
│                              [5] Compiler               │
│                              merge into markdown wiki   │
│                                     │                   │
│                                     ▼                   │
│                          wiki/ (git-versioned)          │
│                                     │                   │
│                                     ▼                   │
│                              [6] Lint pass (periodic)   │
│                              contradictions, staleness  │
└─────────────────────────────────────────────────────────┘

Consumers: Claude Code / agent reading wiki/ directly (now),
           small chat app: local LLM + wiki loader (later)
```

All stages are idempotent and checkpointed, so any stage can be re-run safely.

---

## 3. Wiki repository layout

Follows the three-layer Karpathy pattern (raw → wiki → schema), split into your two domains:

```
personal-wiki/
├── SCHEMA.md              # rules: page format, tags, conflict policy,
│                          #        how agents should read/write this wiki
├── index.md               # catalog: every page + one-line summary
├── log.md                 # append-only timeline of every change
├── raw/                   # Layer 1 — immutable source snapshots
│   └── email/2026/07/<message-id>.md   # normalized email text + headers
├── wiki/
│   ├── profile/           # durable personal facts
│   │   ├── identity.md            # addresses, IDs, key dates
│   │   ├── people/<name>.md       # relationships, context per person
│   │   ├── preferences.md         # dietary, travel, vendor preferences
│   │   ├── health.md              # (optional, see privacy tiers)
│   │   ├── work.md                # employer, role, projects, commitments
│   │   └── finances-overview.md   # accounts existence, not balances
│   └── records/           # practical, dated records
│       ├── subscriptions.md       # service, cost, renewal date, cancel URL
│       ├── purchases/2026.md      # receipts, warranties, return windows
│       ├── travel/<trip-slug>.md  # bookings, confirmation numbers
│       ├── deadlines.md           # rolling list, auto-expired by lint
│       └── accounts.md            # services you hold accounts with
└── pending/               # review queue: proposed changes awaiting approval
```

Key conventions (codified in SCHEMA.md):

- Every fact line carries an inline citation: `- Prefers aisle seats [email:2026-03-14, <msg-id>]`.
- Facts have an optional `valid_until` for time-bound items (bookings, deadlines).
- `profile/` pages are slowly-changing and merged carefully; `records/` pages are mostly append/expire.
- The whole repo is a **git repository**. Every compiler commit = one approved batch. This gives you free audit history, diffs, and rollback.
- Size budget: keep `wiki/` under ~100k tokens for whole-context loading; `index.md` enables selective loading beyond that.

---

## 4. Pipeline stages in detail

### Stage 1 — Sync worker (Stalwart → local store)

- Authenticate to Stalwart's JMAP endpoint with a dedicated **API key / app password** on your account (read-only intent; the worker never writes to mailboxes except optionally adding a `processed` keyword).
- Incremental sync via `Email/changes` with a persisted `sinceState` token, then `Email/get` for new IDs (subject, from, to, date, text body, message-id). This is the canonical JMAP incremental pattern and avoids re-scanning.
- Normalize each message: strip HTML to text, drop tracking pixels/footers, collapse quoted reply chains to the newest content, snapshot into `raw/email/…`.
- Record every message in SQLite: `messages(msg_id, date, from, subject, hash, status)` where status ∈ fetched → triaged → extracted → reviewed → compiled / skipped.
- Trigger: `launchd` job (e.g. every 6h, or nightly). Webhook trigger added in Phase 4.

### Stage 2 — Filter and triage

Two cheap layers before spending LLM tokens on extraction:

1. **Rules (no LLM):** skip newsletters/marketing (List-Unsubscribe header, known bulk senders), skip your own outbound duplicates, skip previously-seen content hashes. Allowlist/denylist of senders in a config file.
2. **LLM triage (single small call per message):** classify into `{profile_signal, record, both, ignore}` plus a rough importance score. Prompt returns strict JSON. Anything `ignore` is marked skipped but remains in SQLite so decisions are auditable and reversible.

Expect this to discard 80–95% of typical mailbox volume before extraction.

### Stage 3 — Extraction

- One call per surviving message to your local OpenAI-compatible API, with a strict JSON schema output:

```json
{
  "facts": [
    {
      "domain": "profile|record",
      "target_page": "profile/people/jane.md",
      "operation": "add|update|expire",
      "statement": "Jane's birthday is 14 August",
      "entities": ["Jane"],
      "valid_until": null,
      "confidence": 0.92,
      "evidence_quote": "…verbatim snippet from the email…"
    }
  ]
}
```

- The prompt includes the relevant existing wiki page(s) (looked up via `target_page` guess + index) so the model proposes *updates and contradictions*, not just blind additions.
- Validation layer (deterministic code, not LLM): every fact must have an `evidence_quote` that actually appears in the source email — this is your primary hallucination guard. Facts failing the check are dropped or flagged.
- Failed/oversized messages go to a dead-letter list for manual inspection.

### Stage 4 — Review queue

- Approved facts are the only thing that ever touches `wiki/`.
- Each pending item is written to `pending/` as a proposed diff against the target page, with the evidence quote and a link to the raw email.
- **Interface:** start with a CLI (`wiki-review` showing one item at a time: approve / edit / reject / always-trust-this-sender). Optionally a tiny local web page later — same queue, nicer for mobile.
- **Modes:**
  - *Bootstrap mode (start here):* everything requires approval. Your reject/edit decisions are logged.
  - *Threshold mode:* once the base is solid, auto-approve `confidence ≥ T` for senders/domains you've marked trusted; everything else still queues. T and trust lists live in config.
- Rejections are stored with reasons — later usable as few-shot examples to improve the triage/extraction prompts.

### Stage 5 — Compiler

- Applies approved facts to markdown pages: insert under the right section, update contradicted lines (old value moved to a `History` footnote, not deleted), expire dated items.
- Regenerates `index.md` entries for touched pages, appends to `log.md`, commits to git with a summary message.
- Dedupe: before adding, check for an existing semantically-equal line on the page (exact/normalized match first; LLM comparison only when ambiguous).

### Stage 6 — Lint pass (weekly)

A scheduled LLM pass over the wiki itself, per the Karpathy loop:

- Flag contradictions across pages, dangling links, stale `valid_until` items, and pages that have grown incoherent.
- Output is a lint report into `pending/` — fixes go through the same review queue, never applied silently.

---

## 5. Backfill strategy (full mailbox history)

- **Direction: newest-first.** Recent facts are most useful immediately, and older emails often just confirm or predate them.
- Query historical mail via JMAP `Email/query` sorted by `receivedAt` descending, paged in batches (e.g. 200 messages), through the identical Stage 2–5 flow. Same code path, no special backfill logic beyond the pager.
- **Throughput planning:** the constraint is your local LLM. If triage ≈ 1–2s and extraction ≈ 5–15s per message, then a 50k-message mailbox with a 90% triage discard rate ≈ 50k triage calls + ~5k extractions — roughly 1–2 days of continuous processing. Run it as a background queue with checkpointing (SQLite status column) so it survives restarts and can be paused.
- **Review-load control:** backfill will flood the approval queue. Mitigations: review grouped by target page rather than per email; process one month at a time; and consider raising the triage importance bar for mail older than ~3 years.
- Milestone checkpoint after the first 3 months of history: review prompt quality, adjust filters, then continue.

---

## 6. Query side (consumers)

**Now — agent on files.** Point Claude Code (or any file-reading agent) at the repo. `SCHEMA.md` instructs agents how to navigate: read `index.md` first, load only relevant pages. Obsidian works as a human browser/editor over the same folder.

**Later — small chat app.** A thin local web UI calling your local LLM API:

- Under ~100k wiki tokens: load `index.md` + relevant pages selected by a cheap routing call (ask the model which pages to load given the question), then answer with citations.
- If the wiki outgrows that: add local embeddings (e.g. a small embedding model on the same API, vectors in SQLite) as a page-selector — retrieval over *compiled pages*, which stays far more accurate than chunk-RAG over raw email.

Because both consumers read the same markdown, nothing on the ingest side changes.

---

## 7. Future data sources

The pipeline boundary is the **adapter → normalized document** step; everything downstream is shared.

- **SMS/text messages:** forward to a dedicated address on your Stalwart server (many SMS-forwarding apps can send email) — they arrive through the existing email adapter with a sender rule tagging them `source: sms`. Zero new infrastructure.
- **Calendar:** Stalwart itself supports CalDAV and JMAP for Calendars, so a calendar adapter can pull events from the same server with the same credentials.
- **Real-time ingest:** enable Stalwart webhooks for message-delivery events, pointed at a small local listener that enqueues a sync. Batch remains the reliability backstop.
- **Documents/notes:** a watched drop folder feeding the same normalize step.

---

## 8. Security and privacy

- All traffic stays on the LAN: Stalwart, the pipeline, the LLM API, and the wiki live on/behind the Mac mini. Verify the LLM endpoint is not internet-exposed.
- Dedicated Stalwart API key for the pipeline; never reuse your primary password.
- **Privacy tiers in SCHEMA.md:** mark certain pages (e.g. `health.md`, financial detail) as tier-restricted. The chat app and agent instructions exclude restricted tiers unless explicitly requested. Never store credentials, full card numbers, or 2FA codes — extraction prompt and a regex post-filter both enforce this.
- Backups: the wiki is a git repo — mirror to a second local disk. SQLite DB backed up alongside. Raw email snapshots are redundant with Stalwart itself, so they can be pruned if disk matters.

---

## 9. Phased rollout

**Phase 0 — Foundations (1–2 evenings)**
Repo scaffold (SCHEMA.md, index.md, log.md, git init). Stalwart API key + verify JMAP access with a raw `Email/query` call. Confirm local LLM API handles JSON-constrained output reliably.

**Phase 1 — Sync + triage (week 1)**
Stage 1 and 2 working end-to-end on the last 30 days of mail. Output: SQLite full of classified messages. Tune sender rules until triage decisions look right.

**Phase 2 — Extraction + review + compile (weeks 2–3)**
Stages 3–5 with the CLI review tool, still on recent mail only. Success test: ask an agent pointed at the wiki 10 personal questions and get sourced, correct answers.

**Phase 3 — Backfill (weeks 3–6, background)**
Newest-first historical processing with checkpointing. Grouped review sessions. Prompt refinements fed by your reject/edit history.

**Phase 4 — Automation + polish**
Threshold-based auto-approval for trusted senders. Weekly lint pass scheduled. Webhook-triggered real-time sync. Optional web review UI and chat app.

**Phase 5 — New sources**
SMS forwarding address, calendar adapter, drop folder.

---

## 10. Key risks and mitigations

| Risk | Mitigation |
|---|---|
| Extraction hallucination | Mandatory verbatim `evidence_quote` verified in code; human review; git rollback |
| Review fatigue during backfill | Group by page, month-sized batches, trust rules, importance bar for old mail |
| Wiki bloat / degraded answers | Token budget, `valid_until` expiry, weekly lint, records/ vs profile/ split |
| Local LLM too slow for backfill | Queue with checkpoints; triage model can be smaller than extraction model |
| Duplicate/conflicting facts | Content-hash dedupe, page-aware extraction (sees current page), contradiction-to-History policy |
| Sensitive data sprawl | Privacy tiers, hard-blocked patterns (credentials, card numbers), LAN-only |
| Pipeline bugs corrupt wiki | Compiler is the only writer; everything is a reviewed git commit |

---

## 11. Suggested stack summary

- Python 3.12, `uv` for env management
- `httpx` for JMAP calls, `openai` client pointed at your local endpoint
- SQLite (stdlib) for state; markdown wiki in git
- `launchd` plists for scheduling on macOS
- CLI review tool with `rich`/`textual`; later FastAPI + single HTML page for web review/chat