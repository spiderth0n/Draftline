import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
NOVEL = ROOT / "examples" / "novel"
NDA = ROOT / "examples" / "nda-template"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def novel(tmp_path: Path) -> Path:
    """A writable git copy of the sample novel with a v1 tag."""
    import shutil

    dst = tmp_path / "novel"
    shutil.copytree(NOVEL, dst)
    git(dst, "init", "-q", "-b", "main")
    git(dst, "add", ".")
    git(dst, "commit", "-q", "-m", "first draft")
    git(dst, "tag", "v1")
    return dst
