# OKF Adoption Design

Adopt Open Knowledge Format (OKF) v0.2 to give the wiki pipeline machine-readable metadata for duplicate detection, staleness tracking, and provenance. This addresses the root cause of duplicate and stale content: the upkeep agent currently has no structured signals to work with.

## Approach

Prompt + validation layer (Approach 2). Update all wiki prompts to emit OKF-conformant pages. Add a Python validation step after GoHome writes files -- validation failures feed into the existing failed events pipeline (retry/dismiss from dashboard).

## OKF Scope: Core + Trust

Adopted from OKF v0.2 (spec stored at `docs/references/okf/SPEC.md`):

- Sections 1-9, 11 (bundle structure, concept docs, provenance/trust/lifecycle, cross-linking, actor convention, index/log files, conformance)
- Omitted: Section 10 (Attested Computations), Section 12 (Versioning), Section 13 (Changelog), Appendix A

### Frontmatter fields used

**Required on every concept page:**

- `type` -- one of: `Profile`, `Record`, `Transaction`, `Booking`, `Account`, `Subscription`, `Insurance`, `Medical`, `Utility` (extensible, not enforced to this list)
- `generated: { by: kumanikki/gohome, at: <ISO 8601> }` -- who wrote it and when

**Recommended:**

- `title` -- display name
- `description` -- one-line summary for index generation
- `status` -- `draft | stable | deprecated` (default: `stable`)
- `stale_after` -- `YYYY-MM-DD` for time-bound facts
- `sources` -- structured email provenance with `id`, `resource`, `title`, `last_modified`
- `verified` -- added when a human approves an upkeep fix via review flow

### Citation format change

Inline `[email:date, msg_id]` citations are replaced by:
- `sources` entries in frontmatter with stable `id` keys
- Footnote references in the body keyed to those `id` values

### Actor convention

- `kumanikki/gohome` for agent-generated content
- `human:<email>` for human-verified content

## Directory Structure

Preferred paths are guidance in prompts, not hard validation rules. The real constraint is: no duplicates across pages.

Preferred layout:

```
wiki/
  profile/
    identity.md
    preferences.md
    people/<name>.md
  records/
    accounts.md
    subscriptions.md
    insurance/<policy>.md
    healthcare/<year>.md
    deadlines.md
    purchases/<year>.md
    transactions/<year>.md
    transactions/<year>/<slug>.md
    bookings/<slug>.md
    utilities/<year>/<month>.md
```

## Validation Layer

Runs after GoHome writes/modifies wiki files. Failures raise `RuntimeError`, caught by `process_next_event`, which marks the event as `failed`.

### Hard failures

1. Frontmatter exists on every `.md` file in `wiki/` (excluding `index.md`, `log.md`)
2. `type` field present and non-empty
3. `generated` field present with `by` and `at` sub-fields
4. `sources` well-formed if present (each entry has `resource`)
5. Duplicate detection on wiki_write: if a newly written page shares `sources[].resource` with an existing page and has overlapping `type`/title, fail with a message identifying the duplicate

### Warnings (logged, not rejected)

- Missing `stale_after` on time-bound types
- Missing `description`
- Deprecated pages still in index

### Where it runs

- `handle_wiki_write` -- after GoHome returns, validate touched files
- `handle_wiki_upkeep_fix` -- after GoHome returns, validate touched files
- NOT on `handle_wiki_upkeep` (read-only scan)

### Detecting which files changed

Snapshot file mtimes in the `wiki/` directory before the GoHome call, diff after to find changed/new files.

## Prompt Updates

### wiki_write.txt (updated)

- Requires OKF frontmatter (`type`, `generated`, `sources`)
- Shows expected page format with frontmatter + footnote citations
- Lists preferred directory paths as guidance
- Instructs agent to check index.md and existing pages before creating new pages
- Instructs use of `stale_after` for time-bound facts
- Instructs agent to update `index.md` and append to `log.md`

### upkeep.txt (rewritten)

Replaces vague "find duplicates" with mechanical checks:

- `today >= stale_after` -- mark `status: deprecated`, move content to History
- Shared `sources[].resource` across pages -- flag as duplicate
- Missing required frontmatter -- flag as issue
- `status: deprecated` older than 30 days -- suggest removal
- Contradictions: compare pages with same `type` and overlapping `sources`

### upkeep_fix.txt (minor update)

- Preserve/update OKF frontmatter when fixing issues
- Set `verified: { by: human:<user>, at: <now> }` on human-approved fixes

### upkeep_migrate.txt (new)

One-shot prompt for migration run:

- Add OKF frontmatter to all existing pages lacking it
- Convert inline `[email:date, msg_id]` citations to `sources` + footnotes
- Consolidate duplicate pages (keep most detailed, deprecate others)
- Merge stray directories (`finance/`, `financial/`, `profiles/`) into preferred paths
- Regenerate `index.md` and `log.md` to OKF format

## Index and Log Format

### index.md (OKF section 8)

```markdown
---
okf_version: "0.2"
---

# Personal Wiki

* [Identity](wiki/profile/identity.md) - Name, email, phone, address
* [Accounts](wiki/records/accounts.md) - Bank, brokerage, and service accounts
```

Descriptions pulled from each page's `description` frontmatter. Regenerated after wiki_write and upkeep_fix.

### log.md (OKF section 9)

```markdown
# Wiki Update Log

## 2026-07-16
* **Creation**: Added [Sanco Inn Booking](wiki/records/bookings/sanco-inn-2026.md).
* **Update**: Added stock holdings to [Accounts](wiki/records/accounts.md).
```

New entries appended in this format. Existing entries left as-is.

## Migration Strategy

One-shot upkeep run using the `upkeep_migrate.txt` prompt:

1. Update all prompts and add validation layer
2. Add `upkeep_migrate` event type and handler
3. Trigger migration via dashboard or CLI
4. GoHome migrates existing pages to OKF format, consolidates duplicates
5. Validation layer checks the result
6. Any failures go through the normal retry/dismiss flow

## SCHEMA.md Update

Updated to reference OKF spec and document the frontmatter profile. Replaces the current inline citation format documentation with the OKF sources + footnotes approach.

## CLAUDE.md Update

One-line addition pointing at `docs/references/okf/SPEC.md` for wiki format context.
