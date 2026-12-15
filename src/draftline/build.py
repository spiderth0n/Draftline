"""Build a project to HTML, EPUB 3 (pure-Python zip) and PDF (optional)."""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import markdown
from .numbering import prepare, problems
from .project import DraftlineError, Project
from .stats import stats

FORMATS = ("html", "epub", "pdf")

BOOK_CSS = """
:root{color-scheme:light dark}
body{font:1.05rem/1.7 Georgia,'Times New Roman',serif;max-width:42rem;margin:0 auto;padding:1rem}
h1,h2,h3{line-height:1.25}
h1{font-size:1.9rem;margin-top:2.4rem}
p{margin:.7rem 0}
.byline{opacity:.7;margin-top:-.5rem}
.disclaimer{border:2px solid #b8860b;background:rgba(184,134,11,.12);padding:.7rem 1rem;
border-radius:6px;font-family:system-ui,sans-serif;font-size:.9rem}
hr.scene-break{border:0;text-align:center;margin:1.6rem 0}
hr.scene-break::after{content:"\\2022 \\2022 \\2022";letter-spacing:.6em;opacity:.6}
blockquote{margin:1rem 0;padding-left:1rem;border-left:3px solid rgba(127,127,127,.5);opacity:.9}
pre{overflow:auto;background:rgba(127,127,127,.12);padding:.6rem;border-radius:6px}
nav.toc ol{padding-left:1.2rem}
section.chapter{page-break-before:always}
@media print{body{max-width:none}}
"""


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "draftline"


def _disclaimer_html(project: Project) -> str:
    if not project.disclaimer:
        return ""
    return f'<div class="disclaimer" role="note"><strong>Notice:</strong> {html.escape(project.disclaimer)}</div>'


def _body_sections(project: Project) -> list[tuple[str, str, str]]:
    """(section id, title, rendered html) for every section."""
    out = []
    for p in prepare(project):
        body = markdown.render(p.markdown, id_prefix=p.section.id + "-")
        out.append((p.section.id, p.section.title, body))
    return out


def build_html(project: Project) -> str:
    secs = _body_sections(project)
    toc = "".join(
        f'<li><a href="#sec-{html.escape(sid)}">{html.escape(title)}</a></li>' for sid, title, _ in secs
    )
    chapters = "\n".join(
        f'<section class="chapter" id="sec-{html.escape(sid)}">\n{body}\n</section>' for sid, _, body in secs
    )
    by = f'<p class="byline">{html.escape(project.author)}</p>' if project.author else ""
    return (
        f'<!DOCTYPE html>\n<html lang="{html.escape(project.language)}"><head><meta charset="utf-8"/>'
        '<meta name="viewport" content="width=device-width,initial-scale=1"/>'
        f"<title>{html.escape(project.title)}</title><style>{BOOK_CSS}</style></head><body>\n"
        f"<header><h1>{html.escape(project.title)}</h1>{by}{_disclaimer_html(project)}</header>\n"
        f'<nav class="toc"><h2>Contents</h2><ol>{toc}</ol></nav>\n{chapters}\n</body></html>\n'
    )


# ---------------------------------------------------------------- EPUB

_XHTML_HEAD = (
    '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
    '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
    'lang="{lang}" xml:lang="{lang}">\n<head><meta charset="utf-8"/><title>{title}</title>'
    '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n<body>\n'
)
_XHTML_TAIL = "\n</body>\n</html>\n"
EPUB_CSS = BOOK_CSS.replace(":root{color-scheme:light dark}\n", "").replace("max-width:42rem;margin:0 auto;", "")


def _xhtml(project: Project, title: str, body: str) -> str:
    return (
        _XHTML_HEAD.format(lang=html.escape(project.language), title=html.escape(title))
        + body
        + _XHTML_TAIL
    )


def build_epub(project: Project, target: Any) -> None:
    """Write an EPUB 3 file. `target` is a path or a binary file object."""
    secs = _body_sections(project)
    book_id = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "draftline:" + project.title))
    modified = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    files: dict[str, str] = {}

    by = f'<p class="byline">{html.escape(project.author)}</p>' if project.author else ""
    files["OEBPS/title.xhtml"] = _xhtml(
        project,
        project.title,
        f"<h1>{html.escape(project.title)}</h1>{by}{_disclaimer_html(project)}",
    )
    names = []
    for idx, (sid, title, body) in enumerate(secs, 1):
        fn = f"s{idx:03d}.xhtml"
        names.append((sid, title, fn))
        files[f"OEBPS/{fn}"] = _xhtml(project, title, f'<section class="chapter">\n{body}\n</section>')
    nav_items = "\n".join(f'<li><a href="{fn}">{html.escape(t)}</a></li>' for _, t, fn in names)
    files["OEBPS/nav.xhtml"] = _xhtml(
        project,
        "Contents",
        '<nav epub:type="toc" id="toc"><h1>Contents</h1>\n<ol>\n' + nav_items + "\n</ol></nav>",
    )
    ncx_points = "\n".join(
        f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{html.escape(t)}</text></navLabel>'
        f'<content src="{fn}"/></navPoint>'
        for i, (_, t, fn) in enumerate(names, 1)
    )
    files["OEBPS/toc.ncx"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f'<head><meta name="dtb:uid" content="{book_id}"/></head>'
        f"<docTitle><text>{html.escape(project.title)}</text></docTitle><navMap>{ncx_points}</navMap></ncx>"
    )
    files["OEBPS/style.css"] = EPUB_CSS
    manifest = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '<item id="css" href="style.css" media-type="text/css"/>',
        '<item id="title" href="title.xhtml" media-type="application/xhtml+xml"/>',
    ]
    spine = ['<itemref idref="title"/>']
    for i, (_, _, fn) in enumerate(names, 1):
        manifest.append(f'<item id="c{i}" href="{fn}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{i}"/>')
    creator = f"<dc:creator>{html.escape(project.author)}</dc:creator>" if project.author else ""
    files["OEBPS/content.opf"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" '
        f'xml:lang="{html.escape(project.language)}">\n'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="bookid">{book_id}</dc:identifier>'
        f"<dc:title>{html.escape(project.title)}</dc:title>{creator}"
        f"<dc:language>{html.escape(project.language)}</dc:language>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>\n'
        "<manifest>\n" + "\n".join(manifest) + '\n</manifest>\n<spine toc="ncx">\n'
        + "\n".join(spine)
        + "\n</spine>\n</package>\n"
    )
    container = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    stamp = (2026, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(target, "w") as z:
        # The mimetype entry must be first and stored uncompressed.
        z.writestr(zipfile.ZipInfo("mimetype", stamp), "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr(zipfile.ZipInfo("META-INF/container.xml", stamp), container, zipfile.ZIP_DEFLATED)
        for name, content in files.items():
            z.writestr(zipfile.ZipInfo(name, stamp), content, zipfile.ZIP_DEFLATED)


# ----------------------------------------------------------------- PDF


def build_pdf(project: Project, target: Path) -> tuple[Path | None, str]:
    """Try weasyprint, then pandoc. Returns (path or None, reason)."""
    page = build_html(project)
    try:
        import weasyprint  # type: ignore[import-not-found]

        weasyprint.HTML(string=page).write_pdf(str(target))
        return target, "weasyprint"
    except ImportError:
        pass
    except Exception as e:  # pragma: no cover - depends on the local install
        return None, f"weasyprint failed: {e}"
    if shutil.which("weasyprint"):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.html"
            src.write_text(page, encoding="utf-8")
            r = subprocess.run(["weasyprint", str(src), str(target)], capture_output=True, text=True)
            if r.returncode == 0:
                return target, "weasyprint (cli)"
    if shutil.which("pandoc"):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.html"
            src.write_text(page, encoding="utf-8")
            r = subprocess.run(
                ["pandoc", str(src), "-o", str(target)], capture_output=True, text=True
            )
            if r.returncode == 0:
                return target, "pandoc"
            return None, "pandoc found but PDF conversion failed (is a PDF engine installed?)"
    return None, "no PDF engine found (install weasyprint or pandoc to enable PDF)"


# ------------------------------------------------------------ orchestration


def build_all(
    project: Project, out: str | Path, formats: Iterable[str] = FORMATS
) -> dict[str, Any]:
    """Build the requested formats. Returns {"files": {fmt: path}, "skipped": {fmt: why}, ...}."""
    wanted = list(formats)
    bad = [f for f in wanted if f not in FORMATS]
    if bad:
        raise DraftlineError(f"unknown format(s): {', '.join(bad)} (choose from {', '.join(FORMATS)})")
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = slug(project.title)
    files: dict[str, str] = {}
    skipped: dict[str, str] = {}
    if "html" in wanted:
        p = out_dir / f"{stem}.html"
        p.write_text(build_html(project), encoding="utf-8")
        files["html"] = str(p)
    if "epub" in wanted:
        p = out_dir / f"{stem}.epub"
        build_epub(project, p)
        files["epub"] = str(p)
    if "pdf" in wanted:
        p, why = build_pdf(project, out_dir / f"{stem}.pdf")
        if p:
            files["pdf"] = str(p)
        else:
            skipped["pdf"] = why
    return {
        "files": files,
        "skipped": skipped,
        "warnings": problems(project),
        "total_words": stats(project)["total_words"],
    }
