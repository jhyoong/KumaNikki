import re
from pathlib import Path

import yaml

_RESERVED = {"index.md", "log.md"}

# validate_after_write's message is stored in events.error and rendered in the
# web UI, so it is capped: a badly drifted wiki can produce hundreds of lines.
_MAX_REPORTED_ERRORS = 20

# Frontmatter delimiters must each occupy a line of their own. Matching a bare
# "---" substring would truncate the block at a value like "Q3 --- final".
_OPEN_RE = re.compile(r"---[ \t]*\r?\n")
_CLOSE_RE = re.compile(r"^---[ \t]*\r?$", re.M)


class FrontmatterError(Exception):
    """A page has a frontmatter block that is not parseable as YAML."""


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
        raise FrontmatterError(
            f"{path.name}: invalid YAML frontmatter: {e}"
        ) from e
    if not isinstance(fm, dict):
        return None
    return fm


def _parse_or_skip(path: Path) -> dict | None:
    """parse_frontmatter, treating unparseable YAML as 'nothing to see'.

    validate_page already reports broken YAML, so the duplicate detector
    stays quiet about it rather than aborting the whole scan.
    """
    try:
        return parse_frontmatter(path)
    except FrontmatterError:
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


def validate_page(path: Path) -> list[str]:
    try:
        fm = parse_frontmatter(path)
    except FrontmatterError as e:
        return [str(e)]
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
        targets = [p for p in sorted(wiki_dir.rglob("*.md")) if p.is_file()]

    for path in targets:
        if path.name in _RESERVED:
            continue
        errors.extend(validate_page(path))
    return errors


def detect_duplicate_sources(
    wiki_dir: Path, new_files: list[Path]
) -> list[str]:
    # Callers mix relative (config.WIKI_PATH) and absolute paths; normalise so
    # relative_to and the self-exclusion check below both work.
    wiki_dir = Path(wiki_dir).resolve()
    targets = [Path(f).resolve() for f in new_files]

    source_index: dict[str, list[tuple[Path, str]]] = {}
    for page in sorted(wiki_dir.rglob("*.md")):
        if page.name in _RESERVED or not page.is_file():
            continue
        fm = _parse_or_skip(page)
        if not fm:
            continue
        page_type = fm.get("type", "")
        for resource in _iter_source_resources(fm):
            source_index.setdefault(resource, []).append((page, page_type))

    duplicates = []
    seen = set()
    for new_file in targets:
        if new_file.name in _RESERVED:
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


def snapshot_mtimes(wiki_dir: Path) -> dict[Path, float]:
    """Record the mtime of every markdown file under wiki_dir.

    A missing wiki_dir yields an empty snapshot rather than raising: GoHome
    may be about to create it.
    """
    snapshot: dict[Path, float] = {}
    for path in Path(wiki_dir).rglob("*.md"):
        try:
            if not path.is_file():
                continue
            snapshot[path] = path.stat().st_mtime
        except OSError:
            # Broken symlink, or removed between rglob and stat. Either way
            # there is nothing to validate.
            continue
    return snapshot


def changed_files(wiki_dir: Path, before: dict[Path, float]) -> list[Path]:
    after = snapshot_mtimes(wiki_dir)
    changed = []
    for path, mtime in after.items():
        prev = before.get(path)
        if prev is None or mtime > prev:
            changed.append(path)
    return changed


def validate_after_write(
    wiki_dir: Path,
    before_snapshot: dict[Path, float],
    check_duplicates: bool = True,
) -> None:
    """Raise if the pages written since before_snapshot are not OKF-conformant.

    Raising is the point: process_next_event records the message against the
    event, so a bad GoHome write surfaces as a retryable failure instead of
    silently landing in the wiki.
    """
    touched = changed_files(wiki_dir, before_snapshot)
    md_files = sorted(
        f for f in touched if f.suffix == ".md" and f.name not in _RESERVED
    )
    if not md_files:
        return

    errors = validate_wiki_dir(wiki_dir, only_files=md_files)
    if check_duplicates:
        errors.extend(detect_duplicate_sources(wiki_dir, new_files=md_files))

    if not errors:
        return

    lines = [f"  - {e}" for e in errors[:_MAX_REPORTED_ERRORS]]
    remaining = len(errors) - len(lines)
    if remaining > 0:
        lines.append(f"  ... and {remaining} more")
    raise RuntimeError("OKF validation failed:\n" + "\n".join(lines))
