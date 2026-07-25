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
