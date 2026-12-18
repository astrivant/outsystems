"""Describe the reviewed string-output process interface used by schema tooling."""

from pathlib import Path
from subprocess import CompletedProcess

class Processes:
    def run(
        self,
        command: list[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        capture_output: bool = False,
        input: str | None = None,
        text: bool = True,
        timeout: float | None = None,
    ) -> CompletedProcess[str]: ...
