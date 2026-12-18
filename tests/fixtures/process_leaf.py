"""
Expose a deterministic ready signal before blocking as an owned test worker.
"""

from __future__ import annotations

import argparse
import logging
import threading


def main() -> None:
    """
    Report readiness and block until the test owner terminates this process.

    Returns:
        None: Normal execution waits for owner cancellation.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    logging.info("Fixture worker started")
    print("ready", flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main()
