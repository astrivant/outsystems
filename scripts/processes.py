"""
Run bounded tools and clean up their observed subprocess trees on interruption.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import psutil

from scripts import env

if TYPE_CHECKING:
    from typing import BinaryIO

__all__ = ["run_tool"]


def run_tool(arguments: list[str], timeout: float, child_environment: dict[str, str] | None = None, output: BinaryIO | None = None) -> None:
    """
    Execute one tool and stop descendants across process groups when interrupted.

    Args:
        arguments (list[str]): Explicit executable and arguments, excluding credentials.
        timeout (float): Maximum execution seconds before cooperative termination and bounded cleanup.
        child_environment (dict[str, str] | None): Optional explicit child snapshot; the supplied mapping stays unchanged.
        output (BinaryIO | None): Optional owner-managed private diagnostic sink; otherwise inherit visible tool output.

    Returns:
        None: The process completed successfully.

    Raises:
        subprocess.CalledProcessError: The tool returned a failure status.
        subprocess.TimeoutExpired: The execution budget elapsed after cleanup.
        KeyboardInterrupt: The caller interrupted the tool after cleanup.
    """
    logging.info("Tool started: executable=%s timeout=%ss", Path(arguments[0]).name, timeout)
    snapshot = dict(env if child_environment is None else child_environment)
    process = (
        subprocess.Popen(arguments, start_new_session=True, env=snapshot)
        if output is None
        else subprocess.Popen(arguments, start_new_session=True, env=snapshot, stdout=output, stderr=subprocess.STDOUT)
    )
    try:
        status = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired, KeyboardInterrupt:
        # Capture ownership while the parent exists; workers may create independent sessions.
        try:
            descendants = psutil.Process(process.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            descendants = []
        for child in reversed(descendants):
            try:
                child.terminate()
            except psutil.NoSuchProcess:
                pass
        process.terminate()
        _, remaining = psutil.wait_procs(descendants, timeout=5)
        for child in remaining:
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        psutil.wait_procs(remaining, timeout=5)
        raise
    logging.info("Tool finished: executable=%s status=%s", Path(arguments[0]).name, status)
    if status:
        raise subprocess.CalledProcessError(status, arguments)
