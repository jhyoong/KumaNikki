# validate.py
import re
from pathlib import Path

import yaml

_RESERVED = {"index.md", "log.md"}

# validate_after_write's message is stored in events.error and rendered in the
# web UI, so it is capped: a badly drifted wiki can produce hundreds of lines.
MAX_REPORTED_ERRORS = 20
# Page errors alone must never crowd out the duplicate report, which is the
# class an operator most needs to see. Each category gets a floor.
_MIN_REPORTED_PER_CATEGORY = 5

# Frontmatter delimiters must each occupy a line of their own. Matching a bare
# "---" substring would truncate the block at a value like "Q3 --- final".
_OPEN_RE = re.compile(r"---[ \t]*\r?\n")
_CLOSE_RE = re.compile(r"^---[ \t]*\r?$", re.M)


def _skipped(path: Path, exclude: set[str] | None) -> bool:
    """Whether a markdown file is out of scope as a wiki page.

    `exclude` is supplied by the caller rather than read from config here:
    which non-page markdown lives in the wiki root (the approval guidelines,
    the schema doc) is deployment configuration, and this module stays free
    of any config import so it can be tested and reused standalone.
    """
    return path.name in _RESERVED or (exclude is not None and path.name in exclude)


class FrontmatterError(Exception):
    """A page has a frontmatter block that is not parseable as YAML."""

    def __init__(self, path: Path, detail: str):
        self.path = path
        # `detail` is kept separate so callers can relabel the path (see
        # validate_page's `base` handling) without re-parsing the message.
        self.detail = detail
        super().__init__(f"{path.name}: invalid YAML frontmatter: {detail}")


def parse_frontmatter(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8", errors="replace")
    opening = _OPEN_RE.match(text)
    if opening is None:
        return None
    closing = _CLOSE_RE.search(text, opening.end())
    if closing is None:
        return None
    try:
        fm = yaml.safe_load(text[opening.end():closing.start()])
    except yaml.YAMLError as e:
        raise FrontmatterError(path, str(e)) from e
    if not isinstance(fm, dict):
        return None
    return fm


def _parse_or_skip(path: Path) -> dict | None:
    """parse_frontmatter, treating unreadable pages as 'nothing to see'.

    validate_page already reports broken YAML and unreadable files, so the
    duplicate detector stays quiet about them rather than aborting the scan.
    """
    try:
        return parse_frontmatter(path)
    except (FrontmatterError, OSError):
        return None


def _iter_source_resources(fm: dict):
    """Yield usable source resource strings, skipping malformed entries."""
    sources = fm.get("sources")
    if not isinstance(sources, list):
        return
    for src in sources:
        if not isinstance(src, dict):
            continue
        resource = src.get("resource")
        if isinstance(resource, str) and resource:
            yield resource


def _display_path(path: Path, base: Path) -> str:
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def _label(path: Path, base: Path | None) -> str:
    """How a page is named in error messages.

    Without a base this is the bare filename, which is ambiguous once pages
    are nested (two `identity.md` in different folders read identically).
    Callers that know the wiki root pass it and get a relative path instead.
    """
    return path.name if base is None else _display_path(path, base)


def validate_page(path: Path, base: Path | None = None) -> list[str]:
    label = _label(path, base)
    try:
        fm = parse_frontmatter(path)
    except FrontmatterError as e:
        return [f"{label}: invalid YAML frontmatter: {e.detail}"]
    except OSError as e:
        # Deleted or unreadable since it was listed. Report it as a validation
        # failure rather than letting a bare errno escape to the operator.
        return [f"{label}: unreadable: {e}"]
    if fm is None:
        return [f"{label}: missing YAML frontmatter"]

    errors = []
    if not fm.get("type"):
        errors.append(f"{label}: missing required field 'type'")

    gen = fm.get("generated")
    if not isinstance(gen, dict):
        errors.append(f"{label}: missing required field 'generated'")
    else:
        if "by" not in gen:
            errors.append(f"{label}: missing 'generated.by'")
        if "at" not in gen:
            errors.append(f"{label}: missing 'generated.at'")

    sources = fm.get("sources")
    if sources is not None:
        if not isinstance(sources, list):
            errors.append(f"{label}: 'sources' must be a list")
        else:
            for i, src in enumerate(sources):
                if not isinstance(src, dict) or "resource" not in src:
                    errors.append(f"{label}: sources[{i}] missing 'resource'")

    return errors


def validate_wiki_dir(
    wiki_dir: Path,
    only_files: list[Path] | None = None,
    base: Path | None = None,
    exclude: set[str] | None = None,
) -> list[str]:
    errors = []
    if only_files is not None:
        targets = only_files
    else:
        targets = [p for p in sorted(wiki_dir.rglob("*.md")) if p.is_file()]

    for path in targets:
        if _skipped(path, exclude):
            continue
        errors.extend(validate_page(path, base=base))
    return errors


def detect_duplicate_sources(
    wiki_dir: Path, new_files: list[Path], exclude: set[str] | None = None
) -> list[str]:
    # Callers mix relative (config.WIKI_PATH) and absolute paths; normalise so
    # relative_to and the self-exclusion check below both work.
    wiki_dir = Path(wiki_dir).resolve()
    targets = [Path(f).resolve() for f in new_files]

    source_index: dict[str, list[tuple[Path, str]]] = {}
    for page in sorted(wiki_dir.rglob("*.md")):
        if _skipped(page, exclude) or not page.is_file():
            continue
        fm = _parse_or_skip(page)
        if not fm:
            continue
        # Resolve to match the resolved `targets` below. Without this a
        # symlinked page sits on both sides under two different keys and the
        # self-exclusion check reports it as duplicating itself.
        resolved = page.resolve()
        page_type = fm.get("type", "")
        for resource in _iter_source_resources(fm):
            source_index.setdefault(resource, []).append((resolved, page_type))

    duplicates = []
    seen = set()
    for new_file in targets:
        if _skipped(new_file, exclude):
            continue
        fm = _parse_or_skip(new_file)
        if not fm:
            continue
        new_type = fm.get("type", "")
        if not new_type:
            continue
        for resource in _iter_source_resources(fm):
            for existing_path, existing_type in source_index.get(resource, []):
                if existing_path == new_file or existing_type != new_type:
                    continue
                # One message per unordered pair: both sides may be in
                # new_files, and a page may list the same resource twice.
                # Key on paths, not formatted strings, so the common
                # already-seen case costs no path formatting.
                key = (resource, frozenset({new_file, existing_path}),
                       str(new_type))
                if key in seen:
                    continue
                seen.add(key)
                rel_new = _display_path(new_file, wiki_dir)
                rel_existing = _display_path(existing_path, wiki_dir)
                duplicates.append(
                    f"Duplicate source '{resource}': "
                    f"{rel_new} overlaps with {rel_existing} "
                    f"(both type '{new_type}')"
                )
    return duplicates


def snapshot_mtimes(wiki_dir: Path) -> dict[Path, int]:
    """Record the mtime of every markdown file under wiki_dir, in nanoseconds.

    Nanosecond integers avoid float rounding entirely and survive a JSON
    round-trip exactly, which matters because event_loop persists snapshots
    across retries.

    A missing wiki_dir yields an empty snapshot rather than raising: GoHome
    may be about to create it.
    """
    snapshot: dict[Path, int] = {}
    for path in Path(wiki_dir).rglob("*.md"):
        try:
            if not path.is_file():
                continue
            snapshot[path] = path.stat().st_mtime_ns
        except OSError:
            # Broken symlink, or removed between rglob and stat. Either way
            # there is nothing to validate.
            continue
    return snapshot


def changed_files(wiki_dir: Path, before: dict[Path, int]) -> list[Path]:
    after = snapshot_mtimes(wiki_dir)
    changed = []
    for path, mtime in after.items():
        prev = before.get(path)
        # `!=`, not `>`: a page stamped backwards has still been rewritten.
        if prev is None or mtime != prev:
            changed.append(path)
    return changed


def _cap_errors(page_errors: list[str], dupe_errors: list[str]) -> list[str]:
    """Trim to MAX_REPORTED_ERRORS without letting one category starve the other.

    Each category keeps at least _MIN_REPORTED_PER_CATEGORY slots when it has
    that much to say; unused slots go to the other category.
    """
    page_quota = min(
        len(page_errors),
        max(
            MAX_REPORTED_ERRORS - _MIN_REPORTED_PER_CATEGORY,
            MAX_REPORTED_ERRORS - len(dupe_errors),
        ),
    )
    dupe_quota = min(len(dupe_errors), MAX_REPORTED_ERRORS - page_quota)
    return page_errors[:page_quota] + dupe_errors[:dupe_quota]


def validate_after_write(
    wiki_dir: Path,
    before_snapshot: dict[Path, int],
    check_duplicates: bool = True,
    exclude: set[str] | None = None,
) -> None:
    """Raise if the pages written since before_snapshot are not OKF-conformant.

    Raising is the point: process_next_event records the message against the
    event, so a bad GoHome write surfaces as a retryable failure instead of
    silently landing in the wiki.
    """
    touched = changed_files(wiki_dir, before_snapshot)
    md_files = sorted(
        f for f in touched if f.suffix == ".md" and not _skipped(f, exclude)
    )
    if not md_files:
        return

    page_errors = validate_wiki_dir(
        wiki_dir, only_files=md_files, base=wiki_dir, exclude=exclude
    )
    dupe_errors = []
    if check_duplicates:
        dupe_errors = detect_duplicate_sources(
            wiki_dir, new_files=md_files, exclude=exclude
        )

    total = len(page_errors) + len(dupe_errors)
    if not total:
        return

    shown = _cap_errors(page_errors, dupe_errors)
    lines = [f"  - {e}" for e in shown]
    remaining = total - len(shown)
    if remaining > 0:
        lines.append(f"  ... and {remaining} more")
    raise RuntimeError(
        f"OKF validation failed in {wiki_dir}:\n" + "\n".join(lines)
    )
