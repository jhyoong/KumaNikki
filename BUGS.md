# Known Bugs

Open defects that are understood but not yet fixed. Each entry records what is
wrong, how to reproduce it, and why it has not been addressed.

---

## 1. Concurrent `run_loop` calls have no shared lock

**Severity:** High -- causes false failures and can double-process events.

Four independent code paths call `event_loop.run_loop`, each guarded by its own
lock (or none). None of them exclude each other:

| Call site | Guard |
|---|---|
| `cli.py:149` -- `sync_poll` thread in `cmd_start` | local `sync_lock` (`cli.py:131`) |
| `web.py:60` -- `start_background_processor` thread | **none** |
| `web.py:83` -- `trigger_pipeline` | `_pipeline_lock` (`web.py:35`) |
| `webhook.py:23` -- `_trigger_pipeline` | `_run_lock` (`webhook.py:15`) |

This is reachable by construction, not just in theory: `cmd_start` (`cli.py:179`)
calls `web.main()`, which calls `start_background_processor`. So the sync poll
thread and the web background processor run `run_loop` concurrently whenever
`kumanikki start` is used -- the documented preferred way to run the project.

### Consequence 1: two threads can claim the same event

`store.py:13` opens SQLite with `check_same_thread=False`, and in
`process_next_event` the read at `event_loop.py:354` and the status write at
`event_loop.py:358` are not atomic:

```python
event = store.next_pending_event()      # thread A and B both see event 7
...
store.mark_event(event["id"], "processing")
```

Both threads can select the same pending event and run its handler twice. For
`wiki_write` that means GoHome is invoked twice for one email.

### Consequence 2: OKF validation cross-contaminates (reproduced)

`handle_wiki_write` and `handle_wiki_upkeep_fix` snapshot mtimes across the whole
wiki directory, so a handler's "files I changed" set actually means "files anyone
changed while I was running". With thread A writing a valid page and thread B
writing an invalid one, **both** events fail:

```
thread A (wrote a perfectly valid page): FAILED: OKF validation failed
  - pageB.md: missing YAML frontmatter
thread B (wrote the bad page)          : FAILED: OKF validation failed
  - pageB.md: missing YAML frontmatter
```

Thread A is marked `failed` for a page it never touched.

This is made worse by the retry-snapshot mechanism: because snapshots are
persisted per event (deliberately, to stop a retry from silently passing over a
still-broken wiki), a cross-contaminated failure now *sticks* across retries
instead of clearing itself on the next attempt.

### Why it is still open

The concurrency predates OKF adoption; that work only made the symptom visible.
Fixing it properly means picking one ownership model for the event loop and
routing all four call sites through it, which touches `cli.py`, `web.py` and
`webhook.py` together. Worth its own change rather than being folded into a
feature branch.

**Likely fix:** a single process-wide lock in `event_loop` around
`process_next_event`, used by all four call sites. `run_loop` calls
`process_next_event` in a plain loop, so a non-reentrant lock is safe here. That
also closes the double-claim in Consequence 1.

---

## 2. `kumanikki run` and `kumanikki status` crash with `KeyError: 'extracted'`

**Severity:** Medium -- two CLI commands are unusable.

`cmd_run` (`cli.py:47`) and `cmd_status` (`cli.py:92`) both read
`stats['extracted']`, but `Store.get_stats()` never returns that key. It returns
`messages`, `pending`, `processing`, `triaged`, `written`, `failed` and
`reviews_pending`.

Both commands raise `KeyError: 'extracted'` today:

- `cmd_status` fails on its fifth `print`, so the command produces partial output
  then dies.
- `cmd_run` fails only *after* the sync and the full event loop have already run,
  so the work is done and committed to SQLite but the summary never prints. The
  failure looks alarming while actually being harmless.

Presumably a leftover from a pipeline stage that was removed. The fix is to drop
the two lines, or to reinstate an `extracted` count in `get_stats()` if that
stage is meant to come back.
