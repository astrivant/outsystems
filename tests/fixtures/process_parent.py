"""
Start a separate-session worker and report its ready PID for deterministic cleanup tests.
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import threading
from pathlib import Path


def main() -> None:
    """
    Keep an owned child alive after its readiness handshake.

    Returns:
        None: Normal execution waits for the test owner's interruption.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    logging.info("Fixture parent started")
    with subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("process_leaf.py"))], stdout=subprocess.PIPE, start_new_session=True
    ) as child:
        assert child.stdout is not None
        assert child.stdout.readline() == b"ready\n"
        print(child.pid, flush=True)
        threading.Event().wait()


if __name__ == "__main__":
    main()
