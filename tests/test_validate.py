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
