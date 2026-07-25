import os
import time
from pathlib import Path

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


# --- Helpers for hardening tests -------------------------------------------

_GOOD_GEN = "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\n"

# YAML that PyYAML cannot parse at all.
_BROKEN_YAML = "type: [unclosed\n"


def _write(path, frontmatter_yaml, body="# Content\n"):
    """Write a page with a raw frontmatter block, which may be malformed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter_yaml}---\n{body}")
    return path


def _write_dupe_page(path, resource, page_type="Record"):
    return _write(path, (
        f"type: {page_type}\n"
        + _GOOD_GEN
        + "sources:\n"
        f"  - id: src1\n"
        f"    resource: '{resource}'\n"
    ))


class TestMalformedSourcesDoNotCrash:
    """detect_duplicate_sources must tolerate anything an LLM writes."""

    @pytest.mark.parametrize("bad_sources", [
        pytest.param("sources:\n", id="null"),
        pytest.param("sources:\n  - just-a-bare-string\n", id="bare_string"),
        pytest.param("sources:\n  id: src1\n  resource: 'email:x'\n",
                     id="mapping_not_list"),
        pytest.param("sources: 'email:x'\n", id="scalar_not_list"),
        pytest.param("sources:\n  - id: src1\n    resource: { a: 1 }\n",
                     id="dict_resource"),
        pytest.param("sources:\n  - id: src1\n    resource: [1, 2]\n",
                     id="list_resource"),
        pytest.param("sources:\n  - id: src1\n    resource: ''\n",
                     id="empty_resource"),
        pytest.param("sources:\n  - id: src1\n    title: no resource key\n",
                     id="missing_resource"),
    ])
    def test_malformed_sources_no_crash(self, tmp_path, bad_sources):
        wiki = tmp_path / "wiki"
        bad = _write(wiki / "bad.md", "type: Record\n" + _GOOD_GEN + bad_sources)
        good = _write_dupe_page(wiki / "good.md", "email:2026-07-20/abc")

        # Neither direction may raise.
        assert validate.detect_duplicate_sources(wiki, new_files=[good]) == []
        assert validate.detect_duplicate_sources(wiki, new_files=[bad]) == []

    def test_bad_page_does_not_poison_index(self, tmp_path):
        """One unhashable resource on disk must not break other detections."""
        wiki = tmp_path / "wiki"
        _write(wiki / "bad.md", (
            "type: Record\n" + _GOOD_GEN
            + "sources:\n  - id: src1\n    resource: { unhashable: 1 }\n"
        ))
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")

        dupes = validate.detect_duplicate_sources(wiki, new_files=[b])
        assert len(dupes) == 1
        assert "a.md" in dupes[0] and "b.md" in dupes[0]


class TestBrokenYaml:
    def test_parse_frontmatter_raises_frontmatter_error(self, tmp_path):
        page = _write(tmp_path / "bad.md", _BROKEN_YAML)
        with pytest.raises(validate.FrontmatterError) as exc:
            validate.parse_frontmatter(page)
        assert "bad.md" in str(exc.value)

    def test_validate_page_reports_not_raises(self, tmp_path):
        page = _write(tmp_path / "bad.md", _BROKEN_YAML)
        errors = validate.validate_page(page)
        assert len(errors) == 1
        assert "bad.md" in errors[0]
        assert "invalid YAML" in errors[0]
        # Must NOT claim the frontmatter is absent -- it plainly is not.
        assert "missing YAML frontmatter" not in errors[0]

    def test_validate_wiki_dir_reports_bad_and_keeps_going(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write(wiki / "bad.md", _BROKEN_YAML)
        _write(wiki / "good.md", "type: Profile\n" + _GOOD_GEN)
        _write(wiki / "alsobad.md", "type: Profile\n")  # missing generated

        errors = validate.validate_wiki_dir(wiki)
        assert any("bad.md" in e and "invalid YAML" in e for e in errors)
        # The valid page after the broken one is still validated (no abort).
        assert any("alsobad.md" in e and "generated" in e for e in errors)
        assert not any("good.md" in e for e in errors)

    def test_detect_duplicate_sources_skips_broken_page(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write(wiki / "broken.md", _BROKEN_YAML)
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")

        dupes = validate.detect_duplicate_sources(wiki, new_files=[b])
        assert len(dupes) == 1

    def test_broken_new_file_is_skipped(self, tmp_path):
        wiki = tmp_path / "wiki"
        broken = _write(wiki / "broken.md", _BROKEN_YAML)
        assert validate.detect_duplicate_sources(wiki, new_files=[broken]) == []


class TestDelimiterAnchoring:
    def test_inline_dashes_in_value(self, tmp_path):
        """A '---' inside a value must not terminate the frontmatter."""
        page = _write(tmp_path / "test.md", (
            "type: Profile\n"
            "title: Q3 --- final report\n"
            + _GOOD_GEN
        ))
        fm = validate.parse_frontmatter(page)
        assert fm["title"] == "Q3 --- final report"
        assert fm["generated"]["by"] == "kumanikki/gohome"
        # The killer symptom: falsely reporting a field that IS present.
        assert validate.validate_page(page) == []

    def test_dashes_inside_block_scalar(self, tmp_path):
        page = _write(tmp_path / "test.md", (
            "type: Profile\n"
            "note: |\n"
            "  ---\n"
            "  still in the block\n"
            + _GOOD_GEN
        ))
        fm = validate.parse_frontmatter(page)
        assert fm["generated"]["at"] == "2026-07-25T10:00:00Z"
        assert validate.validate_page(page) == []

    def test_unterminated_frontmatter(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text("---\ntype: Profile\n# no closing delimiter\n")
        assert validate.parse_frontmatter(page) is None

    def test_body_horizontal_rule_ignored(self, tmp_path):
        page = _write(
            tmp_path / "test.md",
            "type: Profile\n" + _GOOD_GEN,
            body="# Content\n\nSection\n\n---\n\nMore.\n",
        )
        fm = validate.parse_frontmatter(page)
        assert fm["type"] == "Profile"
        assert validate.validate_page(page) == []

    def test_leading_horizontal_rule_is_not_frontmatter(self, tmp_path):
        """A body starting with a long rule must not look like a delimiter."""
        page = tmp_path / "test.md"
        page.write_text("-----------\n# Heading\n-----------\n")
        assert validate.parse_frontmatter(page) is None

    def test_crlf_frontmatter(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text(
            "---\r\n"
            "type: Profile\r\n"
            "generated: { by: kumanikki/gohome, at: '2026-07-25T10:00:00Z' }\r\n"
            "---\r\n"
            "# Content\r\n"
        )
        fm = validate.parse_frontmatter(page)
        assert fm["type"] == "Profile"
        assert validate.validate_page(page) == []

    def test_trailing_whitespace_on_delimiter(self, tmp_path):
        page = tmp_path / "test.md"
        page.write_text(
            "---\n"
            "type: Profile\n"
            + _GOOD_GEN
            + "---   \n"
            "# Content\n"
        )
        fm = validate.parse_frontmatter(page)
        assert fm["type"] == "Profile"


class TestDuplicateReportShape:
    def test_both_files_new_reports_once(self, tmp_path):
        wiki = tmp_path / "wiki"
        a = _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        dupes = validate.detect_duplicate_sources(wiki, new_files=[a, b])
        assert len(dupes) == 1

    def test_repeated_resource_within_one_page_reports_once(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write(wiki / "b.md", (
            "type: Record\n" + _GOOD_GEN
            + "sources:\n"
            "  - id: src1\n"
            "    resource: 'email:2026-07-20/abc'\n"
            "  - id: src2\n"
            "    resource: 'email:2026-07-20/abc'\n"
        ))
        dupes = validate.detect_duplicate_sources(wiki, new_files=[b])
        assert len(dupes) == 1

    def test_many_pages_does_not_blow_up(self, tmp_path):
        """N pages sharing a resource must yield pair-count, not N*(N-1)."""
        wiki = tmp_path / "wiki"
        pages = [
            _write_dupe_page(wiki / f"p{i}.md", "email:2026-07-20/abc")
            for i in range(10)
        ]
        dupes = validate.detect_duplicate_sources(wiki, new_files=pages)
        assert len(dupes) == 10 * 9 // 2

    def test_untyped_pages_not_reported(self, tmp_path):
        """Two pages both lacking 'type' must not report (both type '')."""
        wiki = tmp_path / "wiki"
        for name in ("a.md", "b.md"):
            _write(wiki / name, (
                _GOOD_GEN
                + "sources:\n  - id: src1\n    resource: 'email:x/abc'\n"
            ))
        dupes = validate.detect_duplicate_sources(wiki, new_files=[wiki / "b.md"])
        assert dupes == []

    def test_ordering_is_deterministic(self, tmp_path):
        wiki = tmp_path / "wiki"
        for i in range(5):
            _write_dupe_page(wiki / f"p{i}.md", f"email:2026-07-2{i}/x")
        _write_dupe_page(wiki / "dupe.md", "email:2026-07-23/x")
        news = sorted(wiki.glob("*.md"))
        first = validate.detect_duplicate_sources(wiki, new_files=news)
        second = validate.detect_duplicate_sources(wiki, new_files=news)
        assert first == second


class TestPathNormalization:
    def test_relative_wiki_dir_absolute_new_files(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        dupes = validate.detect_duplicate_sources(
            Path("wiki"), new_files=[b.resolve()]
        )
        assert len(dupes) == 1
        assert "a.md" in dupes[0] and "b.md" in dupes[0]

    def test_absolute_wiki_dir_relative_new_files(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        dupes = validate.detect_duplicate_sources(
            wiki, new_files=[Path("wiki/b.md")]
        )
        assert len(dupes) == 1

    def test_page_does_not_duplicate_itself(self, tmp_path, monkeypatch):
        """Mixed path forms must not defeat the self-exclusion check."""
        monkeypatch.chdir(tmp_path)
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "only.md", "email:2026-07-20/abc")
        assert validate.detect_duplicate_sources(
            Path("wiki"), new_files=[(wiki / "only.md").resolve()]
        ) == []
        assert validate.detect_duplicate_sources(
            wiki, new_files=[Path("wiki/only.md")]
        ) == []


class TestFilesystemRobustness:
    def test_non_utf8_file_does_not_abort_scan(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "binary.md").write_bytes(b"---\ntype: \xff\xfe Profile\n---\n")
        _write(wiki / "alsobad.md", "type: Profile\n")  # missing generated
        errors = validate.validate_wiki_dir(wiki)
        assert any("alsobad.md" in e for e in errors)

    def test_directory_named_md_is_skipped(self, tmp_path):
        wiki = tmp_path / "wiki"
        (wiki / "notes.md").mkdir(parents=True)
        _write(wiki / "good.md", "type: Profile\n" + _GOOD_GEN)
        assert validate.validate_wiki_dir(wiki) == []
        assert validate.detect_duplicate_sources(wiki, new_files=[]) == []


# A shared corpus of frontmatter that an LLM might plausibly emit badly.
_HOSTILE = [
    "",
    "type: Profile\n",
    _BROKEN_YAML,
    "type: [unclosed\ngenerated: {\n",
    "sources:\n",
    "sources: null\n",
    "sources: 'a string'\n",
    "sources:\n  - null\n",
    "sources:\n  - 42\n",
    "sources:\n  - id: x\n    resource: null\n",
    "sources:\n  - id: x\n    resource: {a: [1, 2]}\n",
    "sources:\n  - [nested, list]\n",
    "type: {a: 1}\n" + _GOOD_GEN,
    "type: Profile\ngenerated: 'not a mapping'\n",
    "type: Profile\ngenerated: []\n",
    "type: Profile\ntitle: has --- inline\n",
    "- just\n- a\n- list\n",
    "just a scalar\n",
    "type: Profile\nnote: |\n  ---\n",
]


class TestNeverRaisesOnHostileInput:
    @pytest.mark.parametrize("fm", _HOSTILE, ids=range(len(_HOSTILE)))
    def test_validate_page_never_raises(self, tmp_path, fm):
        page = _write(tmp_path / "test.md", fm)
        result = validate.validate_page(page)
        assert isinstance(result, list)
        assert all(isinstance(e, str) for e in result)

    @pytest.mark.parametrize("fm", _HOSTILE, ids=range(len(_HOSTILE)))
    def test_detect_duplicate_sources_never_raises(self, tmp_path, fm):
        wiki = tmp_path / "wiki"
        page = _write(wiki / "hostile.md", fm)
        # Also present: a well-formed pair, which must still be detected.
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        result = validate.detect_duplicate_sources(wiki, new_files=[page, b])
        assert isinstance(result, list)
        assert len(result) == 1

    @pytest.mark.parametrize("fm", _HOSTILE, ids=range(len(_HOSTILE)))
    def test_validate_wiki_dir_never_raises(self, tmp_path, fm):
        wiki = tmp_path / "wiki"
        _write(wiki / "hostile.md", fm)
        assert isinstance(validate.validate_wiki_dir(wiki), list)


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

    def test_finds_nested_files(self, tmp_path):
        wiki = tmp_path / "wiki"
        (wiki / "profile").mkdir(parents=True)
        before = validate.snapshot_mtimes(wiki)
        (wiki / "profile" / "identity.md").write_text("new")
        changed = validate.changed_files(wiki, before)
        assert changed == [wiki / "profile" / "identity.md"]

    def test_directory_named_md_is_skipped(self, tmp_path):
        wiki = tmp_path / "wiki"
        (wiki / "notes.md").mkdir(parents=True)
        assert validate.snapshot_mtimes(wiki) == {}
        assert validate.changed_files(wiki, {}) == []

    def test_broken_symlink_is_skipped(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "dangling.md").symlink_to(tmp_path / "gone.md")
        assert validate.snapshot_mtimes(wiki) == {}
        assert validate.changed_files(wiki, {}) == []

    def test_missing_wiki_dir_is_empty(self, tmp_path):
        wiki = tmp_path / "does-not-exist"
        assert validate.snapshot_mtimes(wiki) == {}
        assert validate.changed_files(wiki, {}) == []

    def test_deleted_file_is_not_reported(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        page = wiki / "page.md"
        page.write_text("content")
        before = validate.snapshot_mtimes(wiki)
        page.unlink()
        assert validate.changed_files(wiki, before) == []

    def test_mtimes_are_integer_nanoseconds(self, tmp_path):
        """Integers survive the JSON round-trip through the store exactly."""
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "page.md").write_text("content")
        snapshot = validate.snapshot_mtimes(wiki)
        assert snapshot
        assert all(isinstance(v, int) for v in snapshot.values())

    def test_detects_backwards_mtime(self, tmp_path):
        """A page stamped into the past has still changed."""
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        page = wiki / "page.md"
        page.write_text("content")
        before = validate.snapshot_mtimes(wiki)
        stamp = before[page] - 10_000_000_000
        os.utime(page, ns=(stamp, stamp))
        assert validate.changed_files(wiki, before) == [page]


class TestValidateAfterWrite:
    def test_no_files_touched_passes(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write(wiki / "page.md", "type: Profile\n" + _GOOD_GEN)
        before = validate.snapshot_mtimes(wiki)
        validate.validate_after_write(wiki, before)

    def test_valid_new_page_passes(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        _write(wiki / "page.md", "type: Profile\n" + _GOOD_GEN)
        validate.validate_after_write(wiki, before)

    def test_invalid_new_page_raises(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        (wiki / "page.md").write_text("# No frontmatter\n")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before)
        assert "OKF validation failed" in str(exc.value)
        assert "page.md" in str(exc.value)

    def test_untouched_invalid_page_is_ignored(self, tmp_path):
        """Only what this write touched is judged, not the whole wiki."""
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "preexisting-bad.md").write_text("# No frontmatter\n")
        before = validate.snapshot_mtimes(wiki)
        _write(wiki / "new.md", "type: Profile\n" + _GOOD_GEN)
        validate.validate_after_write(wiki, before)

    def test_reserved_files_are_ignored(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        (wiki / "index.md").write_text("# Index\n")
        (wiki / "log.md").write_text("# Log\n")
        validate.validate_after_write(wiki, before)

    def test_duplicate_source_raises_when_checked(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        before = validate.snapshot_mtimes(wiki)
        _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before, check_duplicates=True)
        assert "Duplicate source" in str(exc.value)

    def test_duplicate_source_allowed_when_unchecked(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        before = validate.snapshot_mtimes(wiki)
        _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        validate.validate_after_write(wiki, before, check_duplicates=False)

    def test_error_list_is_capped(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        for i in range(25):
            (wiki / f"bad{i:02d}.md").write_text("# No frontmatter\n")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before)
        msg = str(exc.value)
        assert msg.count("  - ") == 20
        assert "... and 5 more" in msg

    def test_error_list_not_capped_below_limit(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        for i in range(3):
            (wiki / f"bad{i}.md").write_text("# No frontmatter\n")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before)
        msg = str(exc.value)
        assert msg.count("  - ") == 3
        assert "more" not in msg

    def test_missing_wiki_dir_passes(self, tmp_path):
        wiki = tmp_path / "gone"
        validate.validate_after_write(wiki, {})

    def test_modified_page_becoming_invalid_raises(self, tmp_path):
        """The likeliest real failure: GoHome edits a good page into a bad one."""
        wiki = tmp_path / "wiki"
        page = _write(wiki / "page.md", "type: Profile\n" + _GOOD_GEN)
        before = validate.snapshot_mtimes(wiki)
        time.sleep(0.05)
        page.write_text("# GoHome dropped the frontmatter\n")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before)
        assert "page.md" in str(exc.value)

    def test_modified_page_staying_valid_passes(self, tmp_path):
        wiki = tmp_path / "wiki"
        page = _write(wiki / "page.md", "type: Profile\n" + _GOOD_GEN)
        before = validate.snapshot_mtimes(wiki)
        time.sleep(0.05)
        page.write_text(
            "---\ntype: Profile\n" + _GOOD_GEN + "---\n# Rewritten body\n"
        )
        validate.validate_after_write(wiki, before)

    def test_message_names_the_wiki_dir(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        (wiki / "page.md").write_text("# No frontmatter\n")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before)
        assert f"OKF validation failed in {wiki}" in str(exc.value)

    def test_same_basename_in_different_dirs_is_distinguishable(self, tmp_path):
        wiki = tmp_path / "wiki"
        (wiki / "profile").mkdir(parents=True)
        (wiki / "records").mkdir(parents=True)
        before = validate.snapshot_mtimes(wiki)
        (wiki / "profile" / "identity.md").write_text("# No frontmatter\n")
        (wiki / "records" / "identity.md").write_text("# No frontmatter\n")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before)
        msg = str(exc.value)
        assert os.path.join("profile", "identity.md") in msg
        assert os.path.join("records", "identity.md") in msg

    def test_duplicates_survive_page_error_truncation(self, tmp_path):
        """Duplicates are what the operator most needs; never truncate them all."""
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        _write_dupe_page(wiki / "seed0.md", "email:2026-07-20/r0")
        _write_dupe_page(wiki / "seed1.md", "email:2026-07-20/r1")
        _write_dupe_page(wiki / "seed2.md", "email:2026-07-20/r2")
        before = validate.snapshot_mtimes(wiki)
        for i in range(30):
            (wiki / f"bad{i:02d}.md").write_text("# No frontmatter\n")
        for i in range(3):
            _write_dupe_page(wiki / f"dupe{i}.md", f"email:2026-07-20/r{i}")
        with pytest.raises(RuntimeError) as exc:
            validate.validate_after_write(wiki, before, check_duplicates=True)
        msg = str(exc.value)
        assert "Duplicate source" in msg
        assert msg.count("  - ") == 20
        assert "... and 13 more" in msg


class TestUnreadableFiles:
    """An OSError must be reported as a validation error, never escape raw."""

    def test_vanished_file_is_reported(self, tmp_path):
        errors = validate.validate_page(tmp_path / "gone.md")
        assert len(errors) == 1
        assert "gone.md" in errors[0]
        assert "unreadable" in errors[0]

    def test_vanished_file_in_only_files_does_not_raise(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        errors = validate.validate_wiki_dir(wiki, only_files=[wiki / "gone.md"])
        assert any("unreadable" in e for e in errors)

    def test_unreadable_file_is_reported(self, tmp_path):
        if os.geteuid() == 0:
            pytest.skip("root can read anything")
        page = _write(tmp_path / "locked.md", "type: Profile\n" + _GOOD_GEN)
        page.chmod(0o000)
        try:
            errors = validate.validate_page(page)
            assert len(errors) == 1
            assert "unreadable" in errors[0]
        finally:
            page.chmod(0o644)

    def test_detect_duplicate_sources_skips_unreadable_page(self, tmp_path):
        if os.geteuid() == 0:
            pytest.skip("root can read anything")
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        b = _write_dupe_page(wiki / "b.md", "email:2026-07-20/abc")
        locked = _write_dupe_page(wiki / "locked.md", "email:2026-07-20/xyz")
        locked.chmod(0o000)
        try:
            dupes = validate.detect_duplicate_sources(wiki, new_files=[b])
            assert len(dupes) == 1
        finally:
            locked.chmod(0o644)

    def test_detect_duplicate_sources_skips_vanished_new_file(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "a.md", "email:2026-07-20/abc")
        assert validate.detect_duplicate_sources(
            wiki, new_files=[wiki / "gone.md"]
        ) == []

    def test_validate_after_write_reports_vanished_file(self, tmp_path):
        """The real race: the file is gone between snapshot and validation."""
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        page = wiki / "page.md"
        page.write_text("# No frontmatter\n")
        touched = validate.changed_files(wiki, {})
        assert touched == [page]
        page.unlink()
        # Simulating the race directly: only_files still names the dead path.
        errors = validate.validate_wiki_dir(wiki, only_files=touched, base=wiki)
        assert any("unreadable" in e for e in errors)


class TestErrorLabels:
    def test_default_label_is_basename(self, tmp_path):
        page = _write(tmp_path / "sub" / "identity.md", "type: Profile\n")
        errors = validate.validate_page(page)
        assert errors[0].startswith("identity.md:")

    def test_base_label_is_relative_path(self, tmp_path):
        wiki = tmp_path / "wiki"
        page = _write(wiki / "profile" / "identity.md", "type: Profile\n")
        errors = validate.validate_page(page, base=wiki)
        assert errors[0].startswith(os.path.join("profile", "identity.md") + ":")

    def test_base_label_on_broken_yaml(self, tmp_path):
        wiki = tmp_path / "wiki"
        page = _write(wiki / "profile" / "identity.md", _BROKEN_YAML)
        errors = validate.validate_page(page, base=wiki)
        assert len(errors) == 1
        assert errors[0].startswith(os.path.join("profile", "identity.md") + ":")
        assert "invalid YAML" in errors[0]

    def test_base_label_on_missing_frontmatter(self, tmp_path):
        wiki = tmp_path / "wiki"
        (wiki / "profile").mkdir(parents=True)
        page = wiki / "profile" / "identity.md"
        page.write_text("# No frontmatter\n")
        errors = validate.validate_page(page, base=wiki)
        assert errors[0].startswith(os.path.join("profile", "identity.md") + ":")

    def test_validate_wiki_dir_passes_base_through(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write(wiki / "profile" / "identity.md", "type: Profile\n")
        errors = validate.validate_wiki_dir(wiki, base=wiki)
        assert any(
            e.startswith(os.path.join("profile", "identity.md") + ":")
            for e in errors
        )

    def test_base_outside_path_falls_back_to_full_path(self, tmp_path):
        page = _write(tmp_path / "elsewhere" / "identity.md", "type: Profile\n")
        errors = validate.validate_page(page, base=tmp_path / "wiki")
        assert errors[0].startswith(str(page) + ":")


class TestSymlinkedPages:
    def test_symlinked_page_does_not_duplicate_itself(self, tmp_path):
        wiki = tmp_path / "wiki"
        real = tmp_path / "outside"
        real.mkdir(parents=True)
        target = real / "record.md"
        _write_dupe_page(target, "email:2026-07-20/abc")
        wiki.mkdir()
        link = wiki / "record.md"
        link.symlink_to(target)
        assert validate.detect_duplicate_sources(wiki, new_files=[link]) == []

    def test_symlink_and_target_both_in_wiki_report_once(self, tmp_path):
        wiki = tmp_path / "wiki"
        target = _write_dupe_page(wiki / "real.md", "email:2026-07-20/abc")
        link = wiki / "alias.md"
        link.symlink_to(target)
        # Same underlying file reached two ways -- not a genuine duplicate.
        assert validate.detect_duplicate_sources(wiki, new_files=[link]) == []

    def test_validate_after_write_ignores_symlink_self_duplicate(self, tmp_path):
        wiki = tmp_path / "wiki"
        real = tmp_path / "outside"
        real.mkdir(parents=True)
        target = real / "record.md"
        _write_dupe_page(target, "email:2026-07-20/abc")
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        (wiki / "record.md").symlink_to(target)
        validate.validate_after_write(wiki, before, check_duplicates=True)


class TestExcludeNonPageMarkdown:
    """Callers own the list of markdown that is not a wiki page.

    validate.py stays free of any config import, so the wiki root's
    guidelines and schema docs are named by the caller, not hardcoded here.
    """

    def test_validate_wiki_dir_honours_exclude(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "SCHEMA.md").write_text("# Schema\n")
        (wiki / "EMAIL_APPROVAL_GUIDELINES.md").write_text("# Guidelines\n")
        errors = validate.validate_wiki_dir(
            wiki, exclude={"SCHEMA.md", "EMAIL_APPROVAL_GUIDELINES.md"}
        )
        assert errors == []

    def test_exclude_supplements_rather_than_replaces_reserved(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "index.md").write_text("# Index\n")
        (wiki / "SCHEMA.md").write_text("# Schema\n")
        errors = validate.validate_wiki_dir(wiki, exclude={"SCHEMA.md"})
        assert errors == []

    def test_exclude_does_not_hide_real_pages(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        (wiki / "SCHEMA.md").write_text("# Schema\n")
        (wiki / "page.md").write_text("# No frontmatter\n")
        errors = validate.validate_wiki_dir(wiki, exclude={"SCHEMA.md"})
        assert len(errors) == 1
        assert "page.md" in errors[0]

    def test_validate_after_write_honours_exclude(self, tmp_path):
        wiki = tmp_path / "wiki"
        wiki.mkdir()
        before = validate.snapshot_mtimes(wiki)
        (wiki / "SCHEMA.md").write_text("# Schema\n")
        validate.validate_after_write(wiki, before, exclude={"SCHEMA.md"})

    def test_detect_duplicate_sources_honours_exclude(self, tmp_path):
        wiki = tmp_path / "wiki"
        _write_dupe_page(wiki / "SCHEMA.md", "email:2026-07-01/abc")
        new = _write_dupe_page(wiki / "page.md", "email:2026-07-01/abc")
        assert validate.detect_duplicate_sources(
            wiki, [new], exclude={"SCHEMA.md"}
        ) == []
        assert validate.detect_duplicate_sources(wiki, [new]) != []
