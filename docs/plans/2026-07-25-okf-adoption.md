# OKF Adoption Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Adopt OKF v0.2 (Core + Trust) to give the wiki pipeline machine-readable metadata for duplicate detection, staleness tracking, and provenance.

**Architecture:** Add a `validate.py` module that parses YAML frontmatter and checks OKF conformance. Hook it into `handle_wiki_write` and `handle_wiki_upkeep_fix` in `event_loop.py` -- validation failures raise `RuntimeError` which the existing failed events pipeline catches. Update all prompt templates to require OKF frontmatter. Add a one-shot migration event type.

**Tech Stack:** Python 3.12, PyYAML (new dependency), existing GoHome CLI for wiki writes.

---

### Task 1: Add PyYAML dependency

**Files:**
- Modify: `pyproject.toml:7` (dependencies list)

**Step 1: Add pyyaml to dependencies**

In `pyproject.toml`, add `"pyyaml>=6.0"` to the `dependencies` list:

```toml
dependencies = [
    "httpx>=0.28.1",
    "python-dotenv>=1.2.2",
    "beautifulsoup4>=4.13.0",
    "fastapi>=0.115",
    "uvicorn>=0.34",
    "mistune>=3.0",
    "pyyaml>=6.0",
]
```

**Step 2: Install**

Run: `cd /Users/macminijh/projects/KumaNikki && uv sync`
Expected: Resolves and installs pyyaml.

**Step 3: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "build: add pyyaml dependency for OKF frontmatter parsing"
```

---

### Task 2: Create validate.py with frontmatter parsing and OKF checks

**Files:**
- Create: `validate.py`
- Test: `tests/test_validate.py`

**Step 1: Write the failing tests**

Create `tests/test_validate.py` with tests for frontmatter parsing and validation:

```python
# tests/test_validate.py
import pytest
import validate


class TestParseFrontmatter:
    def test_valid_frontmatter(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text(
            "---\n"
            "type: Profile\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "---\n"
            "# Content\n"
        )
        fm = validate.parse_frontmatter(page)
        assert fm["type"] == "Profile"
        assert fm["generated"]["by"] == "kumanikki/gohome"

    def test_no_frontmatter(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text("# Just content\nNo frontmatter here.\n")
        fm = validate.parse_frontmatter(page)
        assert fm is None

    def test_empty_frontmatter(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text("---\n---\n# Content\n")
        fm = validate.parse_frontmatter(page)
        assert fm is None


class TestValidatePage:
    def _write_page(self, path, frontmatter_yaml, body="# Content\n"):
        path.write_text(f"---\n{frontmatter_yaml}---\n{body}")

    def test_valid_page(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, (
            "type: Profile\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
        ))
        errors = validate.validate_page(page)
        assert errors == []

    def test_missing_type(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, (
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
        ))
        errors = validate.validate_page(page)
        assert any("type" in e for e in errors)

    def test_missing_generated(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, "type: Profile\n")
        errors = validate.validate_page(page)
        assert any("generated" in e for e in errors)

    def test_generated_missing_by(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, (
            "type: Profile\n"
            "generated: { at: '2026-07-25T10:00:00Z' }\n"
        ))
        errors = validate.validate_page(page)
        assert any("generated.by" in e for e in errors)

    def test_generated_missing_at(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, (
            "type: Profile\n"
            "generated: { by: kumanikki/gohome }\n"
        ))
        errors = validate.validate_page(page)
        assert any("generated.at" in e for e in errors)

    def test_malformed_sources(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, (
            "type: Profile\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "sources:\n"
            "  - id: src1\n"
            "    title: missing resource field\n"
        ))
        errors = validate.validate_page(page)
        assert any("resource" in e for e in errors)

    def test_valid_sources(self, tmp_path):
        page = tmp_path / "test.md"
        self._write_page(page, (
            "type: Profile\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "sources:\n"
            "  - id: src1\n"
            "    resource: 'email:2026-07-25/abc@example.com'\n"
        ))
        errors = validate.validate_page(page)
        assert errors == []

    def test_no_frontmatter_is_error(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text("# No frontmatter\n")
        errors = validate.validate_page(page)
        assert any("frontmatter" in e.lower() for e in errors)


class TestValidateWikiDir:
    def _make_valid_page(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            "type: Profile\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "---\n"
            "# Content\n"
        )

    def test_skips_index_and_log(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "index.md").write_text("# Index\n")
        (wiki / "log.md").write_text("# Log\n")
        self._make_valid_page(wiki / "profile" / "identity.md")
        errors = validate.validate_wiki_dir(wiki)
        assert errors == []

    def test_reports_invalid_page(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "bad.md").write_text("# No frontmatter\n")
        errors = validate.validate_wiki_dir(wiki)
        assert len(errors) > 0

    def test_validates_only_specified_files(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "bad.md").write_text("# No frontmatter\n")
        self._make_valid_page(wiki / "good.md")
        errors = validate.validate_wiki_dir(wiki, only_files=[wiki / "good.md"])
        assert errors == []


class TestDetectDuplicateSources:
    def _make_page(self, path, source_resource):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            "type: Record\n"
            f"title: Page {path.stem}\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "sources:\n"
            f"  - id: src1\n"
            f"    resource: '{source_resource}'\n"
            "---\n"
            "# Content\n"
        )

    def test_no_duplicates(self, tmp_path):
        wiki = tmp_path / "wiki"
        self._make_page(wiki / "a.md", "email:2026-07-20/abc")
        self._make_page(wiki / "b.md", "email:2026-07-21/def")
        dupes = validate.detect_duplicate_sources(
            wiki, new_files=[wiki / "b.md"]
        )
        assert dupes == []

    def test_finds_duplicate(self, tmp_path):
        wiki = tmp_path / "wiki"
        self._make_page(wiki / "a.md", "email:2026-07-20/abc")
        self._make_page(wiki / "b.md", "email:2026-07-20/abc")
        dupes = validate.detect_duplicate_sources(
            wiki, new_files=[wiki / "b.md"]
        )
        assert len(dupes) == 1
        assert "a.md" in dupes[0]
        assert "b.md" in dupes[0]

    def test_same_source_different_type_no_duplicate(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        a = wiki / "a.md"
        a.write_text(
            "---\n"
            "type: Transaction\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "sources:\n"
            "  - id: src1\n"
            "    resource: 'email:2026-07-20/abc'\n"
            "---\n# Content\n"
        )
        b = wiki / "b.md"
        b.write_text(
            "---\n"
            "type: Account\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"
            "sources:\n"
            "  - id: src1\n"
            "    resource: 'email:2026-07-20/abc'\n"
            "---\n# Content\n"
        )
        dupes = validate.detect_duplicate_sources(
            wiki, new_files=[wiki / "b.md"]
        )
        assert dupes == []
```

**Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_validate.py -v`
Expected: All fail with `ModuleNotFoundError: No module named 'validate'`

**Step 3: Write validate.py**

Create `validate.py`:

```python
# validate.py
from pathlib import Path

import yaml

_RESERVED = {"index.md", "log.md"}


def parse_frontmatter(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    end = text.find("---", 3)
    if end == -1:
        return None
    fm = yaml.safe_load(text[3:end])
    if not isinstance(fm, dict):
        return None
    return fm


def validate_page(path: Path) -> list[str]:
    fm = parse_frontmatter(path)
    if fm is None:
        return [f"{path.name}: missing YAML frontmatter"]

    errors = []
    if not fm.get("type"):
        errors.append(f"{path.name}: missing required field 'type'")

    gen = fm.get("generated")
    if not isinstance(gen, dict):
        errors.append(f"{path.name}: missing required field 'generated'")
    else:
        if "by" not in gen:
            errors.append(f"{path.name}: missing 'generated.by'")
        if "at" not in gen:
            errors.append(f"{path.name}: missing 'generated.at'")

    sources = fm.get("sources")
    if sources is not None:
        if not isinstance(sources, list):
            errors.append(f"{path.name}: 'sources' must be a list")
        else:
            for i, src in enumerate(sources):
                if not isinstance(src, dict) or "resource" not in src:
                    errors.append(f"{path.name}: sources[{i}] missing 'resource'")

    return errors


def validate_wiki_dir(
    wiki_dir: Path, only_files: list[Path] | None = None
) -> list[str]:
    errors = []
    if only_files is not None:
        targets = only_files
    else:
        targets = sorted(wiki_dir.rglob("*.md"))

    for path in targets:
        if path.name in _RESERVED:
            continue
        errors.extend(validate_page(path))
    return errors


def detect_duplicate_sources(
    wiki_dir: Path, new_files: list[Path]
) -> list[str]:
    all_pages = sorted(wiki_dir.rglob("*.md"))
    source_index: dict[str, list[tuple[Path, str]]] = {}

    for page in all_pages:
        if page.name in _RESERVED:
            continue
        fm = parse_frontmatter(page)
        if not fm:
            continue
        page_type = fm.get("type", "")
        for src in fm.get("sources", []):
            resource = src.get("resource", "")
            if resource:
                source_index.setdefault(resource, []).append((page, page_type))

    duplicates = []
    for new_file in new_files:
        if new_file.name in _RESERVED:
            continue
        fm = parse_frontmatter(new_file)
        if not fm:
            continue
        new_type = fm.get("type", "")
        for src in fm.get("sources", []):
            resource = src.get("resource", "")
            if not resource:
                continue
            matches = source_index.get(resource, [])
            for existing_path, existing_type in matches:
                if existing_path == new_file:
                    continue
                if existing_type == new_type:
                    rel_new = new_file.relative_to(wiki_dir)
                    rel_existing = existing_path.relative_to(wiki_dir)
                    duplicates.append(
                        f"Duplicate source '{resource}': "
                        f"{rel_new} overlaps with {rel_existing} "
                        f"(both type '{new_type}')"
                    )
    return duplicates
```

**Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_validate.py -v`
Expected: All pass.

**Step 5: Commit**

```bash
git add validate.py tests/test_validate.py
git commit -m "feat: add OKF frontmatter validation module"
```

---

### Task 3: Add mtime snapshot utility and hook validation into event_loop.py

**Files:**
- Modify: `validate.py` (add `snapshot_mtimes` and `changed_files`)
- Modify: `event_loop.py:176-243` (wrap `handle_wiki_write` and `handle_wiki_upkeep_fix`)
- Test: `tests/test_validate.py` (add mtime tests)
- Modify: `tests/test_event_loop.py` (update wiki_write and upkeep_fix tests)

**Step 1: Write failing tests for mtime snapshot**

Add to `tests/test_validate.py`:

```python
import time


class TestMtimeSnapshot:
    def test_detects_new_file(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "existing.md").write_text("old")
        before = validate.snapshot_mtimes(wiki)
        time.sleep(0.05)
        (wiki / "new.md").write_text("new")
        changed = validate.changed_files(wiki, before)
        assert wiki / "new.md" in changed
        assert wiki / "existing.md" not in changed

    def test_detects_modified_file(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        f = wiki / "page.md"
        f.write_text("original")
        before = validate.snapshot_mtimes(wiki)
        time.sleep(0.05)
        f.write_text("modified")
        changed = validate.changed_files(wiki, before)
        assert f in changed

    def test_ignores_unchanged(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "page.md").write_text("content")
        before = validate.snapshot_mtimes(wiki)
        changed = validate.changed_files(wiki, before)
        assert changed == []
```

**Step 2: Run to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_validate.py::TestMtimeSnapshot -v`
Expected: `AttributeError: module 'validate' has no attribute 'snapshot_mtimes'`

**Step 3: Add mtime functions to validate.py**

Append to `validate.py`:

```python
def snapshot_mtimes(wiki_dir: Path) -> dict[Path, float]:
    return {p: p.stat().st_mtime for p in wiki_dir.rglob("*.md")}


def changed_files(
    wiki_dir: Path, before: dict[Path, float]
) -> list[Path]:
    after = snapshot_mtimes(wiki_dir)
    changed = []
    for path, mtime in after.items():
        prev = before.get(path)
        if prev is None or mtime > prev:
            changed.append(path)
    return changed
```

**Step 4: Run mtime tests**

Run: `.venv/bin/python -m pytest tests/test_validate.py::TestMtimeSnapshot -v`
Expected: All pass.

**Step 5: Add validate_after_write helper to validate.py**

Append to `validate.py`:

```python
def validate_after_write(
    wiki_dir: Path,
    before_snapshot: dict[Path, float],
    check_duplicates: bool = True,
) -> None:
    touched = changed_files(wiki_dir, before_snapshot)
    md_files = [f for f in touched if f.suffix == ".md" and f.name not in _RESERVED]
    if not md_files:
        return

    errors = validate_wiki_dir(wiki_dir, only_files=md_files)
    if check_duplicates:
        errors.extend(detect_duplicate_sources(wiki_dir, new_files=md_files))

    if errors:
        raise RuntimeError(
            "OKF validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
        )
```

**Step 6: Hook into handle_wiki_write in event_loop.py**

Modify `handle_wiki_write` in `event_loop.py` (lines 176-199). Add the import at the top of the file and wrap the GoHome call with mtime snapshot + validation:

Add to imports at top of `event_loop.py`:

```python
from pathlib import Path
import validate
```

Replace `handle_wiki_write`:

```python
def handle_wiki_write(store, event):
    payload = json.loads(event["payload"])
    msg_id = payload["msg_id"]
    msg = store.get_message(msg_id)
    if not msg:
        raise ValueError(f"message not found: {msg_id}")

    wiki_dir = Path(config.WIKI_PATH)
    before = validate.snapshot_mtimes(wiki_dir)

    prompt = build_wiki_write_prompt(msg)
    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="wiki_write",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome wiki write failed (exit {result.exit_code}): {result.output}")

    validate.validate_after_write(wiki_dir, before, check_duplicates=True)

    store.insert_event(
        "wiki_updated",
        {"msg_id": msg_id},
        source=event.get("source"), parent_id=event["id"],
    )
```

**Step 7: Hook into handle_wiki_upkeep_fix in event_loop.py**

Replace `handle_wiki_upkeep_fix`:

```python
def handle_wiki_upkeep_fix(store, event):
    payload = json.loads(event["payload"])
    issue = payload["issue"]
    reviewer_note = payload.get("reviewer_note", "")

    wiki_dir = Path(config.WIKI_PATH)
    before = validate.snapshot_mtimes(wiki_dir)

    prompt = build_upkeep_fix_prompt(issue, reviewer_note)
    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="upkeep_fix",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome upkeep fix failed (exit {result.exit_code}): {result.output}")

    validate.validate_after_write(wiki_dir, before, check_duplicates=False)

    store.insert_event(
        "wiki_updated",
        {"upkeep_fix": True},
        source=event.get("source"), parent_id=event["id"],
    )
```

**Step 8: Update test_event_loop.py -- wiki_write test with valid OKF pages**

The existing `test_handle_email_received_creates_triage_event` test in `tests/test_event_loop.py` already uses a fake GoHome, so it won't be affected by validation (GoHome doesn't write files in that test). But any future integration test for `handle_wiki_write` needs valid OKF pages. No existing tests directly call `handle_wiki_write`, so no test changes needed here.

**Step 9: Run all tests**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: All existing tests pass. The event_loop tests don't call `handle_wiki_write` directly with real files, so the validation hook doesn't interfere.

**Step 10: Commit**

```bash
git add validate.py event_loop.py tests/test_validate.py
git commit -m "feat: hook OKF validation into wiki_write and upkeep_fix handlers"
```

---

### Task 4: Add wiki_migrate event type and handler

**Files:**
- Modify: `event_loop.py` (add `handle_wiki_migrate`, `build_migrate_prompt`, register in HANDLERS)
- Modify: `store.py:143-152` (add `wiki_migrate` to `_TYPE_PRIORITY`)
- Modify: `cli.py` (add `migrate` subcommand)
- Modify: `web.py` (add `/api/migrate` POST endpoint)
- Test: `tests/test_event_loop.py` (add migrate handler test)

**Step 1: Write failing test for migrate handler**

Add to `tests/test_event_loop.py`:

```python
def test_handle_wiki_migrate(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "state"))

    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    (wiki_dir / "wiki").mkdir()
    monkeypatch.setattr("config.WIKI_PATH", str(wiki_dir))

    def fake_run_gohome(**kwargs):
        store.insert_audit_entry(
            kwargs["event_id"], kwargs["action"],
            kwargs.get("prompt", ""), kwargs.get("source"),
        )
        return gohome.GoHomeResult(output="Migrated 5 pages", exit_code=0, duration_ms=100)

    monkeypatch.setattr("gohome.run_gohome", fake_run_gohome)

    eid = store.insert_event("wiki_migrate", {}, source="manual")
    store.mark_event(eid, "processing")
    event = store.get_event(eid)
    event_loop.handle_wiki_migrate(store, event)

    events = store.get_events_by_status("pending")
    assert any(e["type"] == "wiki_updated" for e in events)
```

**Step 2: Run to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_event_loop.py::test_handle_wiki_migrate -v`
Expected: `AttributeError: module 'event_loop' has no attribute 'handle_wiki_migrate'`

**Step 3: Add build_migrate_prompt and handle_wiki_migrate to event_loop.py**

Add the prompt builder:

```python
def build_migrate_prompt() -> str:
    return _load_prompt_template("upkeep_migrate")
```

Add the handler:

```python
def handle_wiki_migrate(store, event):
    prompt = build_migrate_prompt()

    result = gohome.run_gohome(
        store=store,
        event_id=event["id"],
        action="migrate",
        prompt=prompt,
        source=event.get("source"),
        work_dir=config.WIKI_PATH,
    )
    if result.exit_code != 0:
        raise RuntimeError(f"GoHome migrate failed (exit {result.exit_code}): {result.output}")

    store.insert_event(
        "wiki_updated",
        {"migrate": True},
        source=event.get("source"), parent_id=event["id"],
    )
```

Add to `HANDLERS` dict:

```python
"wiki_migrate": handle_wiki_migrate,
```

Add to `_TYPE_PRIORITY` in `store.py`:

```python
"wiki_migrate": 6,
"wiki_upkeep": 7,
"email_received": 8,
```

(Bump `wiki_upkeep` and `email_received` up by 1 to make room.)

**Step 4: Add CLI subcommand in cli.py**

Add parser entry:

```python
sub.add_parser("migrate", help="One-shot OKF migration of existing wiki pages")
```

Add command function:

```python
def cmd_migrate():
    import config
    import event_loop
    from store import Store

    store = Store(config.STATE_DIR)
    print("=== KumaNikki Wiki Migration ===\n")
    print("Creating migrate event...")
    store.insert_event("wiki_migrate", {}, source="manual")
    print("Processing...")
    event_loop.run_loop(store)
    print("Done.")
```

Add to commands dict:

```python
"migrate": cmd_migrate,
```

**Step 5: Add web endpoint in web.py**

Add next to the existing `/api/upkeep` endpoint:

```python
@app.post("/api/migrate")
def run_migrate():
    s = get_store()
    s.insert_event("wiki_migrate", {}, source="web")
    threading.Thread(target=trigger_pipeline, args=(app,), daemon=True).start()
    return {"status": "ok", "message": "Migration started"}
```

**Step 6: Run tests**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: All pass.

**Step 7: Commit**

```bash
git add event_loop.py store.py cli.py web.py tests/test_event_loop.py
git commit -m "feat: add wiki_migrate event type, CLI command, and API endpoint"
```

---

### Task 5: Update wiki_write.txt prompt

**Files:**
- Modify: `prompts/wiki_write.txt`

**Step 1: Rewrite the prompt**

Replace the contents of `prompts/wiki_write.txt` with:

```
You are a wiki editor agent. Process this email and update the personal wiki.
Read SCHEMA.md first to understand the structure.

## Email
From: {sender}
Subject: {subject}
Date: {date}

{body}

## Output format (OKF v0.2)

Every wiki page MUST have YAML frontmatter with these fields:

---
type: <one of: Profile, Record, Transaction, Booking, Account, Subscription, Insurance, Medical, Utility>
title: <display name>
description: <one-line summary>
status: stable
stale_after: <YYYY-MM-DD, required for time-bound facts like bookings, deadlines, return windows>
generated:
  by: kumanikki/gohome
  at: <ISO 8601 timestamp of when you write this>
sources:
  - id: <stable short id for this source>
    resource: "email:{date}/{msg_id}"
    title: <email subject or short description>
    last_modified: <YYYY-MM-DD>
---

Use footnote references in the body to cite sources:

- Fact text.[^source-id]

[^source-id]: Source title

## Instructions

1. Read index.md to find existing pages
2. Check if a page already covers this topic BEFORE creating a new one
3. If an existing page covers the topic, update it (add new facts, update frontmatter sources)
4. If no existing page covers the topic, create a new page with full frontmatter
5. Extract durable personal facts from the email (accounts, purchases, bookings, subscriptions, identity details, etc.)
6. Use clear markdown with headings to organize facts
7. For time-bound facts (bookings, deadlines, return windows), set stale_after to the date they expire
8. Update index.md with any new or modified pages
9. Append an entry to log.md in this format:
   ## YYYY-MM-DD
   * **Creation**: Added [Page Title](path/to/page.md).
   * **Update**: Updated [Page Title](path/to/page.md) with new facts.

## Preferred directory layout

- profile/identity.md -- name, email, phone, address
- profile/people/<name>.md -- known contacts
- records/accounts.md -- bank, brokerage, service accounts
- records/subscriptions.md -- active subscriptions
- records/purchases/<year>.md -- purchase summaries
- records/transactions/<year>.md -- transaction summaries
- records/transactions/<year>/<slug>.md -- transaction details
- records/bookings/<slug>.md -- hotel/travel bookings
- records/insurance/<policy>.md -- insurance policies
- records/healthcare/<year>.md -- medical records
- records/utilities/<year>/<month>.md -- utility bills

These paths are guidance. The important rule is: do NOT duplicate facts across multiple pages.
```

**Step 2: Commit**

```bash
git add prompts/wiki_write.txt
git commit -m "feat: update wiki_write prompt to require OKF frontmatter"
```

---

### Task 6: Rewrite upkeep.txt prompt

**Files:**
- Modify: `prompts/upkeep.txt`

**Step 1: Rewrite the prompt**

Replace the contents of `prompts/upkeep.txt` with:

```
You are a wiki maintenance agent. Review the personal wiki for issues.
Read SCHEMA.md first to understand the structure.

## Checks to perform

Run these checks in order. Each is a mechanical comparison, not a judgment call.

### 1. Stale pages
For every page with a stale_after field in frontmatter:
- If today's date >= stale_after, mark status: deprecated in frontmatter
- Move the page's facts to its ## History section
- This is a direct fix, not a review item

### 2. Duplicate sources
For every page, read its sources list in frontmatter.
- If two pages share the same sources[].resource AND have the same type, they are duplicates
- Keep the page with more detail. Set status: deprecated on the other
- Write duplicates to wiki_issues.json for human review

### 3. Missing frontmatter
For every .md file in wiki/ (excluding index.md and log.md):
- If the page has no YAML frontmatter, or is missing type or generated fields, flag it
- Write missing-frontmatter issues to wiki_issues.json

### 4. Contradictions
For pages with the same type and overlapping sources:
- If they state conflicting facts, write the contradiction to wiki_issues.json
- Do NOT fix contradictions -- only document them for human review

### 5. Deprecated cleanup
For pages with status: deprecated where generated.at is more than 30 days ago:
- Suggest removal in wiki_issues.json

## Output

For direct fixes (stale pages), apply the fix and update log.md.

For issues needing review, write to wiki_issues.json:
[{{"type": "duplicate|missing_frontmatter|contradiction|deprecated_cleanup", "description": "...", "affected_pages": [...], "suggested_fix": "..."}}]

Do NOT fix review items. Only document them.
```

**Step 2: Commit**

```bash
git add prompts/upkeep.txt
git commit -m "feat: rewrite upkeep prompt with OKF-based mechanical checks"
```

---

### Task 7: Update upkeep_fix.txt prompt

**Files:**
- Modify: `prompts/upkeep_fix.txt`

**Step 1: Update the prompt**

Replace the contents of `prompts/upkeep_fix.txt` with:

```
You are a wiki maintenance agent. Fix a specific issue that was identified during upkeep and approved by a human reviewer.
Read SCHEMA.md first to understand the structure.

## Issue
Type: {type}
Description: {description}
Affected pages: {affected_pages}
Suggested fix: {suggested_fix}

## Reviewer note
{reviewer_note}

## Instructions
- Apply the fix described above to the affected wiki pages
- Preserve OKF frontmatter on all modified pages (type, generated, sources, status, etc.)
- Update generated.at to the current timestamp on any page you modify
- Add a verified field to pages you fix:
  verified: {{ by: "human:reviewer", at: "<current ISO 8601 timestamp>" }}
- If the issue is about stale facts, set status: deprecated and move facts to ## History
- If the issue is about duplicates, keep the page with more detail, remove or deprecate the other
- If the issue is about contradictions, use the reviewer's note to determine the correct fact
- If the issue is about missing frontmatter, add the required fields (type, generated, sources)
- Update index.md if pages were added, removed, or renamed
- Append a log entry to log.md
- Do not modify pages unrelated to this issue
```

**Step 2: Commit**

```bash
git add prompts/upkeep_fix.txt
git commit -m "feat: update upkeep_fix prompt to preserve OKF frontmatter and add verified field"
```

---

### Task 8: Create upkeep_migrate.txt prompt

**Files:**
- Create: `prompts/upkeep_migrate.txt`

**Step 1: Write the migration prompt**

Create `prompts/upkeep_migrate.txt`:

```
You are a wiki migration agent. Convert all existing wiki pages to OKF v0.2 format.
Read SCHEMA.md first to understand the target structure.

## Migration steps

### 1. Add frontmatter to every page
For each .md file in wiki/ (excluding index.md and log.md):
- Add YAML frontmatter with these required fields:
  - type: choose the best fit from Profile, Record, Transaction, Booking, Account, Subscription, Insurance, Medical, Utility
  - title: derive from the page heading or filename
  - description: one-line summary of the page content
  - status: stable (or deprecated if content is clearly outdated)
  - generated: {{ by: kumanikki/gohome, at: <use the earliest email date cited on the page> }}
- If the page has time-bound content (bookings, deadlines, return windows), add:
  - stale_after: <the date the content expires>

### 2. Convert citations to sources
- Find all inline citations in format [email:date, msg_id] or [email:date]
- Convert each unique citation to a sources entry in frontmatter:
  sources:
    - id: <short-slug-from-msg-id-or-date>
      resource: "email:<date>/<msg_id>"
      title: <derive from context>
      last_modified: <YYYY-MM-DD from the date>
- Replace inline citations with footnote references:
  - Fact text.[^source-id]
  [^source-id]: Source title
- Also convert non-standard citation formats (Evidence/Confidence/Source blocks) to the same footnote style

### 3. Consolidate duplicates
Known duplicates to resolve:
- OCBC 360 Account appears in: records/accounts.md, profile/finances-overview.md, profile/accounting.md
- MariBank account in: records/accounts.md, profile/finances-overview.md, profile/maribank-account.md
- Interactive Brokers holdings in: profile/finances-overview.md, finance/investments.md, finance/personal/investment-holdings.md
- UOB account in: finance/uob-account.md, profile/accounts/uob-account-4942.md

For each duplicate set:
- Pick the page at the most appropriate path as the canonical location
- Merge all facts into that page
- Delete the duplicate pages
- Prefer records/accounts.md for account information

### 4. Consolidate stray directories
- Move pages from finance/, financial/, profiles/, bookings/, travel/ into the preferred layout under profile/ and records/
- Delete empty directories after moving
- These are preferred paths, not strict rules -- the goal is fewer scattered directories

### 5. Regenerate index.md
Rewrite index.md in OKF format:
---
okf_version: "0.2"
---

# Personal Wiki

List every page with a link and its description from frontmatter.
Group by directory.

### 6. Update log.md
Append a migration entry:
## YYYY-MM-DD
* **Migration**: Converted all pages to OKF v0.2 format. Consolidated N duplicate pages. Reorganized directory structure.
```

**Step 2: Commit**

```bash
git add prompts/upkeep_migrate.txt
git commit -m "feat: add one-shot OKF migration prompt"
```

---

### Task 9: Update SCHEMA.md

**Files:**
- Modify: `personal-wiki/SCHEMA.md`

**Step 1: Rewrite SCHEMA.md**

Replace the contents of `personal-wiki/SCHEMA.md` with:

```markdown
# Wiki Schema

Rules governing how this wiki is structured, updated, and consumed.
This wiki follows the Open Knowledge Format (OKF) v0.2.
See `docs/references/okf/SPEC.md` for the full specification.

---

## Page format (OKF v0.2)

Every page (except index.md and log.md) MUST have YAML frontmatter:

```yaml
---
type: Profile              # REQUIRED. One of: Profile, Record, Transaction, Booking, Account, Subscription, Insurance, Medical, Utility
title: Page Title           # Recommended. Display name.
description: One-line summary  # Recommended. Used by index.md.
status: stable              # draft | stable | deprecated. Default: stable.
stale_after: 2026-10-30     # YYYY-MM-DD. Required for time-bound facts.
generated:                  # REQUIRED.
  by: kumanikki/gohome      #   Who wrote it (actor convention).
  at: 2026-07-25T10:00:00Z  #   When it was last meaningfully changed.
verified:                   # Added when a human reviews via the review flow.
  - { by: "human:reviewer", at: 2026-07-26T09:00:00Z }
sources:                    # Provenance: where facts came from.
  - id: src-slug            #   Stable key for footnote references.
    resource: "email:2026-07-25/msg-id"  # Email URI or URL.
    title: Email subject     #   Human-readable label.
    last_modified: 2026-07-25  # When the source last changed.
---
```

Facts use footnote citations keyed to sources[].id:

```markdown
- User holds an OCBC 360 Account ending in 739001.[^ocbc-statement]

[^ocbc-statement]: OCBC e-Statement notification
```

## Page types

### profile/

Slowly-changing, durable personal facts. Merged carefully.

Pages: `identity.md`, `people/<name>.md`, `preferences.md`

### records/

Practical, dated records. Mostly append and expire.

Pages: `accounts.md`, `subscriptions.md`, `purchases/<year>.md`,
`transactions/<year>.md`, `transactions/<year>/<slug>.md`,
`bookings/<slug>.md`, `insurance/<policy>.md`, `healthcare/<year>.md`,
`utilities/<year>/<month>.md`, `deadlines.md`

## Conflict policy

When a new fact contradicts an existing one:

1. The old fact line is moved to a `## History` section at the bottom of the page.
2. The new fact replaces it in the main section with its own citation.
3. Old facts are never silently deleted.

## Staleness

Pages with `stale_after` in frontmatter are stale when `today >= stale_after`.
Stale pages get `status: deprecated` during upkeep.

## Agent instructions

Agents consuming this wiki must:

1. Read `index.md` first to find relevant pages.
2. Load only the pages needed to answer the query.
3. Cite the wiki page and original source when using a fact.
4. Do NOT create duplicate pages. Check index.md and existing pages first.

## Token budget

Keep the total `wiki/` directory under ~100k tokens to allow whole-context loading.
If it grows beyond that, use `index.md` for selective page loading.
```

**Step 2: Commit**

```bash
git add personal-wiki/SCHEMA.md
git commit -m "docs: update SCHEMA.md to document OKF v0.2 frontmatter requirements"
```

---

### Task 10: Store trimmed OKF spec in repo

**Files:**
- Create: `docs/references/okf/SPEC.md`

**Step 1: Fetch and trim the spec**

Fetch the full spec from `https://raw.githubusercontent.com/GoogleCloudPlatform/knowledge-catalog/main/okf/SPEC.md`. Keep sections 1-9 and 11. Remove sections 10 (Attested Computations), 12 (Versioning), 13 (Changes from v0.1), and Appendix A.

Add a header at the top:

```markdown
<!-- 
  Trimmed subset of OKF v0.2 for KumaNikki.
  Source: https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/main/okf/SPEC.md
  Retrieved: 2026-07-25
  
  Sections included: 1-9, 11 (bundle structure, concept docs, provenance/trust/lifecycle,
  cross-linking, actor convention, index/log files, conformance).
  
  Sections omitted: 10 (Attested Computations), 12 (Versioning), 13 (Changes from v0.1),
  Appendix A. These features are not used by KumaNikki.
-->
```

**Step 2: Commit**

```bash
git add docs/references/okf/SPEC.md
git commit -m "docs: add trimmed OKF v0.2 spec reference"
```

---

### Task 11: Update CLAUDE.md

**Files:**
- Modify: `CLAUDE.md`

**Step 1: Add OKF reference**

Add under the `## Architecture` section, after the event flow description:

```markdown
Wiki pages follow OKF v0.2 format (frontmatter with `type`, `generated`, `sources`, `status`, `stale_after`). See `docs/references/okf/SPEC.md` for the spec and `personal-wiki/SCHEMA.md` for the wiki-specific profile.
```

**Step 2: Add `migrate` to CLI section**

Add to the CLI commands list:

```
kumanikki migrate    # One-shot OKF migration of existing wiki pages
```

**Step 3: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: add OKF references to CLAUDE.md"
```

---

### Task 12: Run full test suite and verify

**Step 1: Run all tests**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: All tests pass.

**Step 2: Verify the validation works end-to-end**

Create a temporary wiki page without frontmatter and confirm `validate_page` catches it:

```bash
.venv/bin/python -c "
from pathlib import Path
import validate
import tempfile, os
d = Path(tempfile.mkdtemp())
p = d / 'bad.md'
p.write_text('# No frontmatter\n')
print(validate.validate_page(p))
p.write_text('---\ntype: Record\ngenerated: { by: kumanikki/gohome, at: \"2026-07-25T10:00:00Z\" }\n---\n# Good\n')
print(validate.validate_page(p))
"
```

Expected:
```
['bad.md: missing YAML frontmatter']
[]
```

**Step 3: Final commit if any cleanup needed**

No commit unless fixes are needed.
