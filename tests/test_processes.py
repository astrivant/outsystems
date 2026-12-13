"""
Reproduce tool timeout cleanup with a ready worker in a separate process session.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import psutil
import pytest

from scripts.processes import run_tool


def test_timeout_stops_a_ready_worker_in_another_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Begin the timeout only after the fixture confirms its child is running.

    Args:
        monkeypatch (pytest.MonkeyPatch): Scoped Popen handshake adapter preserving the real process tree.

    Returns:
        None: The descendant has exited after the bounded tool owner reports timeout.
    """
    original = subprocess.Popen
    descendants: list[psutil.Process] = []

    def launch(arguments: list[str], *, start_new_session: bool, env: dict[str, str]) -> subprocess.Popen[bytes]:
        """
        Start the real fixture and synchronously confirm its child before returning.

        Args:
            arguments (list[str]): Explicit fixture launch command.
            start_new_session (bool): The tool owner's session setting.
            env (dict[str, str]): Explicit inherited process snapshot.

        Returns:
            subprocess.Popen[bytes]: Live parent whose child has completed readiness.
        """
        parent = original(arguments, stdout=subprocess.PIPE, start_new_session=start_new_session, env=env)
        assert parent.stdout is not None
        descendants.append(psutil.Process(int(parent.stdout.readline())))
        return parent

    monkeypatch.setattr(subprocess, "Popen", launch)
    with pytest.raises(subprocess.TimeoutExpired):
        run_tool([sys.executable, str(Path(__file__).parent / "fixtures/process_parent.py")], timeout=0.01)
    assert all(not child.is_running() or child.status() == psutil.STATUS_ZOMBIE for child in descendants)


def test_private_tool_output_uses_the_owned_sink(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    """
    Keep private native output away from public stdout and stderr while preserving tool status.

    Args:
        tmp_path (Path): Isolated runtime diagnostic directory.
        capfd (pytest.CaptureFixture[str]): Real inherited file-descriptor capture.

    Returns:
        None: Both native output streams appear only in the owner-provided file.
    """
    path = tmp_path / "native.log"
    with path.open("wb") as output:
        run_tool([sys.executable, "-c", "import sys; print('private-output'); print('private-error', file=sys.stderr)"], 10, output=output)
    captured = capfd.readouterr()
    assert "private-" not in captured.out + captured.err
    assert set(path.read_text().splitlines()) == {"private-output", "private-error"}
