"""
Exercise the installed documentation updater's literal boundaries and repeatable output.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/documentation/update-contents.py"


def update(document: Path, *, check: bool = False) -> subprocess.CompletedProcess[str]:
    """
    Run the actual CLI on an explicit file without inspecting the caller's Git index.

    Args:
        document (Path): Owned synthetic Markdown file.
        check (bool): Select the read-only drift check.

    Returns:
        subprocess.CompletedProcess[str]: Exit status and separate stdout/diagnostic streams.
    """
    return subprocess.run(
        [sys.executable, str(SCRIPT), *(["--check"] if check else []), str(document)],
        cwd=document.parent,
        capture_output=True,
        text=True,
        timeout=15,
    )


@pytest.mark.parametrize("marker", ["toc", "TOC"])
def test_contents_preserves_intro_markers_literals_and_depth(tmp_path: Path, marker: str) -> None:
    """
    Keep the overview and marker spelling while refreshing only bounded contents.

    Args:
        tmp_path (Path): Independent fixture directory outside the repository.
        marker (str): Existing editor marker case.

    Returns:
        None: Source retains its literal sections and the second update is byte-identical.
    """
    document = tmp_path / "README.md"
    prefix = "# Product\n\nUseful overview.\n\n"
    suffix = "\n## Operate\n\n```markdown\n## Literal heading\n```\n\n#### Internal detail\n\nRetained body.\n"
    document.write_text(prefix + f"<!-- {marker}:start -->\nStale\n<!-- {marker}:end -->\n" + suffix)
    first = update(document)
    assert first.returncode == 0, first.stderr
    result = document.read_text()
    assert result.startswith(prefix)
    assert f"<!-- {marker}:start -->" in result
    assert f"<!-- {marker}:end -->" in result
    assert result.count(":start -->") == 1
    contents = result.split(f"<!-- {marker}:start -->", 1)[1].split(f"<!-- {marker}:end -->", 1)[0]
    assert "[Operate](#operate)" in contents
    assert "Literal heading" not in contents
    assert "Internal detail" not in contents
    assert result.endswith(suffix.lstrip("\n"))
    before = document.read_bytes()
    second = update(document)
    assert second.returncode == 0, second.stderr
    assert document.read_bytes() == before
    assert update(document, check=True).returncode == 0


def test_check_reports_drift_without_writing(tmp_path: Path) -> None:
    """
    Preserve authored bytes when the read-only CLI finds missing contents.

    Args:
        tmp_path (Path): Independent fixture directory.

    Returns:
        None: Check mode fails with diagnostics while the original bytes remain unchanged.
    """
    document = tmp_path / "README.md"
    original = b"# Product\n\n## Operate\n\nRetained body.\n"
    document.write_bytes(original)
    result = update(document, check=True)
    assert result.returncode == 1
    assert "Outdated contents" in result.stderr
    assert result.stdout == ""
    assert document.read_bytes() == original
