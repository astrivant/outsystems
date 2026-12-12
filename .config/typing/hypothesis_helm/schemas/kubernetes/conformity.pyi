"""
Describe the reviewed public sparse-cache interface without copying its implementation.
"""

from pathlib import Path

REPOSITORY: str

def git(directory: Path, *arguments: str) -> str: ...
def prepare(
    cache: Path,
    version: str,
    offline: bool = False,
    *,
    read_only: bool = False,
    revision: str | None = None,
) -> str: ...
