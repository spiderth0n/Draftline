import json
import xml.etree.ElementTree as ET
import zipfile

import pytest
from conftest import NDA, NOVEL, git

from draftline import markdown, miniyaml
from draftline.build import build_all, build_epub, build_html
from draftline.numbering import prepare, problems
from draftline.project import DraftlineError, load_project
from draftline.stats import stats, word_count


def test_miniyaml_subset():
    doc = miniyaml.loads(
        """
# comment
title: "Hello: World"   # trailing comment
count: 3
flag: yes
tags: [a, "b, c", 4]
vars:
  x: one
  y: 'it''s'
sections:
  - a.md
  - b.md
people:
  - name: Ann
    role: author
  - name: Bo
"""
    )
    assert doc["title"] == "Hello: World"
    assert doc["count"] == 3 and doc["flag"] is True
    assert doc["tags"] == ["a", "b, c", 4]
    assert doc["vars"] == {"x": "one", "y": "it's"}
    assert doc["sections"] == ["a.md", "b.md"]
    assert doc["people"] == [{"name": "Ann", "role": "author"}, {"name": "Bo"}]
    with pytest.raises(miniyaml.YamlError):
        miniyaml.loads("key: |\n  block")


def test_load_projects():
    novel = load_project(NOVEL)
    assert novel.kind == "book" and novel.title == "The Lamp at Harrow Point"
    assert [s.id for s in novel.sections] == ["01-the-keeper", "02-the-letter"]
    assert novel.sections[0].title == "The Keeper"
    nda = load_project(NDA)
    assert nda.kind == "contract" and nda.numbering
    assert "not legal advice" in nda.disclaimer


def test_missing_manifest(tmp_path):
    with pytest.raises(DraftlineError):
        load_project(tmp_path)


def test_markdown_escapes_html_and_unsafe_links():
    out = markdown.render('<script>alert(1)</script> [x](javascript:alert(1)) **b** *i* `c`')
    assert "<script>" not in out
    assert 'href="#"' in out
    assert "<strong>b</strong>" in out and "<em>i</em>" in out and "<code>c</code>" in out


def test_markdown_blocks():
    out = markdown.render("# T\n\n- a\n- b\n  - nested\n\n1. one\n2. two\n\n* * *\n\n> quote\n")
    assert out.count("<li>") == 5
    assert "<ol>" in out and "<ul>" in out
    assert 'class="scene-break"' in out and "<blockquote>" in out


def test_clause_numbering_and_refs():
    nda = load_project(NDA)
    prepared = {p.section.id: p for p in prepare(nda)}
    assert prepared["01-definitions"].number == "1"
    assert prepared["02-obligations"].number == "2"
    assert "# 1. Definitions" in prepared["01-definitions"].markdown
    assert "## 1.1 Confidential Information" in prepared["01-definitions"].markdown
    assert "## 2.3 Return or destruction" in prepared["02-obligations"].markdown
    # cross references resolve to clause numbers; variables are substituted
    assert "clause 3 apply" in prepared["01-definitions"].markdown
    assert "clause 4" in prepared["02-obligations"].markdown
    assert "[Party A name]" in prepared["01-definitions"].markdown
    assert problems(nda) == []


def test_books_are_not_numbered_by_default():
    for p in prepare(load_project(NOVEL)):
        assert p.number == "" and "# The" in p.markdown


def test_word_counts():
    assert word_count("# Title\n\nOne two **three** [four](http://x.y).") == 5
    st = stats(load_project(NOVEL))
    assert st["section_count"] == 2
    assert st["total_words"] == sum(s["words"] for s in st["sections"]) > 100
    assert st["reading_minutes"] >= 1


def test_html_build_includes_disclaimer_and_numbers():
    page = build_html(load_project(NDA))
    assert "EXAMPLE TEXT ONLY" in page
    assert "1. Definitions" in page and "1.1 Confidential Information" in page


def test_epub_is_valid_zip_with_wellformed_xhtml(tmp_path):
    out = tmp_path / "book.epub"
    build_epub(load_project(NOVEL), out)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        first = z.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/epub+zip"
        names = z.namelist()
        assert "META-INF/container.xml" in names and "OEBPS/content.opf" in names
        for n in names:
            if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
                ET.fromstring(z.read(n))  # raises if not well-formed
        opf = z.read("OEBPS/content.opf").decode()
        assert 'version="3.0"' in opf and "dcterms:modified" in opf
        assert opf.count("<itemref") == 3  # title page + 2 chapters
        assert 'properties="nav"' in opf


def test_build_all_skips_pdf_gracefully(tmp_path):
    res = build_all(load_project(NOVEL), tmp_path, ["html", "epub", "pdf"])
    assert set(res["files"]) >= {"html", "epub"}
    assert ("pdf" in res["files"]) != ("pdf" in res["skipped"])
    with pytest.raises(DraftlineError):
        build_all(load_project(NOVEL), tmp_path, ["docx"])


def test_manifest_roundtrip_of_scaffold(tmp_path):
    from draftline import scaffold

    scaffold.create("contract", tmp_path / "c", "My Deal")
    proj = load_project(tmp_path / "c")
    assert proj.title == "My Deal" and len(proj.sections) == 2
    assert problems(proj) == []
    scaffold.create("book", tmp_path / "b")
    assert load_project(tmp_path / "b").kind == "book"
    with pytest.raises(DraftlineError):
        scaffold.create("book", tmp_path / "b")


def test_replin_manifest_matches_mcp_tools():
    from gen_replin_manifest import build

    from draftline.mcp_server import TOOLS

    committed = json.loads((NOVEL.parent.parent / "replin.manifest.json").read_text())
    assert committed == build()
    assert [t["name"] for t in committed["tools"]] == [t["name"] for t in TOOLS]


def test_git_helper_available(novel):
    git(novel, "status")
