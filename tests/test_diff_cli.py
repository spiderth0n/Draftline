import json

import pytest
from conftest import NDA, git

from draftline import cli
from draftline import diff as diffmod
from draftline.project import DraftlineError, load_project


def test_diff_between_directories():
    old = load_project(NDA, str(NDA / "revisions" / "v1"))
    new = load_project(NDA)
    res = diffmod.diff_projects(old, new)
    ids = {s.id: s.status for s in res.sections}
    assert ids["05-general"] == "added"
    assert ids["02-obligations"] == "modified"
    s = res.summary()
    assert s["words_added"] > 100
    txt = diffmod.render_text(res)
    assert "{+ or that a reasonable person" in txt
    page = diffmod.render_html(res)
    assert "<ins>" in page and "Redline" in page


def test_diff_between_git_tags(novel):
    chapter = novel / "chapters" / "01-the-keeper.md"
    chapter.write_text(chapter.read_text().replace("flickered", "faltered"), encoding="utf-8")
    git(novel, "commit", "-qam", "edit")
    git(novel, "tag", "v2")
    res = diffmod.diff_projects(load_project(novel, "v1"), load_project(novel, "v2"))
    changed = res.changed
    assert [s.id for s in changed] == ["01-the-keeper"]
    html = diffmod.render_fragment(res)
    assert "<del>flickered</del>" in html and "<ins>faltered</ins>" in html
    # working tree vs tag
    chapter.write_text(chapter.read_text() + "\n\nA new closing line.\n", encoding="utf-8")
    res2 = diffmod.diff_projects(load_project(novel, "v2"), load_project(novel))
    assert res2.summary()["words_added"] == 4
    assert diffmod.render_text(res2).count("{+A new closing line.+}") == 1


def test_bad_refs_rejected(novel):
    with pytest.raises(DraftlineError):
        load_project(novel, "no-such-tag")
    with pytest.raises(DraftlineError):
        load_project(novel, "--output=/tmp/x")
    # directories are refused when allow_dir is False (network-facing callers)
    with pytest.raises(DraftlineError):
        load_project(novel, "/tmp", allow_dir=False)


def test_cli_build_stats_diff_new(tmp_path, novel, capsys):
    assert cli.main(["build", "-p", str(novel), "-f", "html,epub", "-o", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o" / "the-lamp-at-harrow-point.epub").exists()
    assert cli.main(["stats", "-p", str(novel), "--json"]) == 0
    capsys.readouterr()
    assert cli.main(["stats", "-p", str(novel), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["section_count"] == 2
    out = tmp_path / "r.html"
    assert cli.main(["diff", "-p", str(novel), "v1", "WORKTREE", "-o", str(out)]) == 0
    assert out.exists()
    assert cli.main(["new", "book", str(tmp_path / "fresh")]) == 0
    assert cli.main(["stats", "-p", str(tmp_path / "missing")]) == 1
