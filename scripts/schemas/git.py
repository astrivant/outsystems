"""
Isolate schema Git operations from repository selectors inherited through Git hooks.
"""

from __future__ import annotations

import logging
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from hypothesis_helm.execution.runtime.processes import Processes

from scripts import env
from scripts.processes import run_tool
from scripts.schemas.exceptions import SchemaError

if TYPE_CHECKING:
    from collections.abc import Mapping

LOGGER = logging.getLogger(__name__)
REPOSITORY_SELECTORS = frozenset(
    {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_CONFIG",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_DIR",
        "GIT_GRAFT_FILE",
        "GIT_IMPLICIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_INTERNAL_SUPER_PREFIX",
        "GIT_OBJECT_DIRECTORY",
        "GIT_NO_REPLACE_OBJECTS",
        "GIT_REPLACE_REF_BASE",
        "GIT_PREFIX",
        "GIT_SHALLOW_FILE",
        "GIT_WORK_TREE",
    }
)


def isolated_environment(source: Mapping[str, str]) -> dict[str, str]:
    """
    Copy process settings while removing caller-owned Git repository selectors.

    Args:
        source (Mapping[str, str]): Central process snapshot or explicit fixture inputs.

    Returns:
        dict[str, str]: Independent environment retaining authentication and ordinary tool settings.
    """
    return {
        key: value
        for key, value in source.items()
        if key not in REPOSITORY_SELECTORS and not key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    }


def git(directory: Path, *arguments: str) -> str:
    """
    Run bounded Git metadata operations in the explicitly selected repository.

    Args:
        directory (Path): Owning checkout or isolated source cache.
        *arguments (str): Git arguments excluding credentials.

    Returns:
        str: Trimmed metadata output.

    Raises:
        SchemaError: Git rejects the requested metadata operation.
    """
    result = Processes().run(
        ["git", "-C", str(directory), *arguments], env=isolated_environment(env), capture_output=True, text=True, timeout=180
    )
    if result.returncode:
        raise SchemaError("Schema Git metadata operation failed")
    return result.stdout.strip()


def upstream_prepare(cache: Path, version: str, revision: str) -> str:
    """
    Execute the upstream sparse-cache API behind an isolated process boundary.

    Tool failure, timeout and interruption propagate after owned-process cleanup.

    Args:
        cache (Path): Revision-specific schema cache retaining the upstream lock.
        version (str): Exact selected Kubernetes patch.
        revision (str): Immutable upstream Git commit.

    Returns:
        str: Original JSON validator configuration from the upstream API.

    """
    LOGGER.info("Preparing isolated upstream schema cache: version=%s", version)
    # The child boundary can be removed when the upstream API accepts an explicit isolated environment.
    with tempfile.TemporaryDirectory(prefix="outsystems-schema-result-") as temporary:
        output = Path(temporary) / "configuration.json"
        run_tool(
            [
                sys.executable,
                "-m",
                "scripts.schemas.upstream",
                "--cache",
                str(cache),
                "--version",
                version,
                "--revision",
                revision,
                "--output",
                str(output),
            ],
            timeout=600,
            child_environment=isolated_environment(env),
        )
        return output.read_text()
