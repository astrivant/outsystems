"""
Exercise real schema-cache Git isolation under repository selectors inherited by hooks.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts import env
from scripts.schemas.git import git, isolated_environment, upstream_prepare


def fixture_git(directory: Path, *arguments: str) -> str:
    """
    Run fixture-only Git operations independently of the test runner's repository.

    Args:
        directory (Path): Temporary fixture directory.
        *arguments (str): Git arguments excluding credentials.

    Returns:
        str: Trimmed fixture output.
    """
    return subprocess.check_output(
        ["git", "-C", str(directory), *arguments], env=isolated_environment(env), stderr=subprocess.DEVNULL, text=True, timeout=15
    ).strip()


def repository(directory: Path) -> None:
    """
    Create a synthetic committed tree with isolated author and signing settings.

    Args:
        directory (Path): Existing temporary fixture directory.

    Returns:
        None: The synthetic repository has a stable HEAD, index and local configuration.
    """
    fixture_git(directory, "init")
    fixture_git(directory, "add", ".")
    fixture_git(
        directory,
        "-c",
        "user.name=Synthetic Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-m",
        "Synthetic schema fixture",
    )


def selectors(parent: Path) -> dict[str, str]:
    """
    Construct the caller-owned selectors that can redirect Git beyond its working directory.

    Args:
        parent (Path): Parent repository whose metadata must remain unchanged.

    Returns:
        dict[str, str]: Hook-style repository and indexed configuration overrides.
    """
    return {
        "GIT_DIR": str(parent / ".git"),
        "GIT_COMMON_DIR": str(parent / ".git"),
        "GIT_WORK_TREE": str(parent),
        "GIT_INDEX_FILE": str(parent / ".git/index"),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "remote.origin.url",
        "GIT_CONFIG_VALUE_0": "file:///synthetic-forbidden-origin",
    }


def metadata(parent: Path) -> dict[str, bytes]:
    """
    Retain independent evidence for the parent repository's protected mutable files.

    Args:
        parent (Path): Synthetic parent repository.

    Returns:
        dict[str, bytes]: Exact HEAD, index and local config bytes.
    """
    return {name: (parent / ".git" / name).read_bytes() for name in ("HEAD", "index", "config")}


def test_git_metadata_preserves_parent_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Direct init/config operations remain confined to the explicit cache directory.

    Args:
        tmp_path (Path): Isolated fixture root.
        monkeypatch (pytest.MonkeyPatch): Scoped central environment overrides.

    Returns:
        None: The cache changes while the parent metadata and caller snapshot remain intact.
    """
    parent, cache = tmp_path / "parent", tmp_path / "cache"
    parent.mkdir()
    cache.mkdir()
    (parent / "work.txt").write_text("synthetic parent\n")
    repository(parent)
    before = metadata(parent)
    overrides = selectors(parent)
    for key, value in overrides.items():
        monkeypatch.setitem(env, key, value)
    git(cache, "init")
    git(cache, "config", "remote.origin.promisor", "true")
    assert git(cache, "config", "--local", "remote.origin.promisor") == "true"
    assert metadata(parent) == before
    assert all(env[key] == value for key, value in overrides.items())


def test_upstream_sparse_preparation_isolated_from_hook_selectors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    A real upstream fetch and sparse checkout preserve the caller's HEAD, index and config.

    Args:
        tmp_path (Path): Isolated local schema origin, parent repository and cache.
        monkeypatch (pytest.MonkeyPatch): Scoped central environment overrides.

    Returns:
        None: The selected local schema is prepared and the parent metadata remains byte-identical.
    """
    parent, origin, cache = tmp_path / "parent", tmp_path / "origin", tmp_path / "cache"
    for directory in (parent, origin, cache):
        directory.mkdir()
    (parent / "work.txt").write_text("synthetic parent\n")
    repository(parent)
    folder = origin / "v1.37.1-standalone-strict"
    folder.mkdir()
    (folder / "pod-v1.json").write_text('{"type":"object"}\n')
    (origin / "LICENSE").write_text("Synthetic license\n")
    repository(origin)
    revision = fixture_git(origin, "rev-parse", "HEAD")
    fixture_git(cache, "clone", "--no-checkout", str(origin), "repository")
    before = metadata(parent)
    overrides = selectors(parent)
    for key, value in overrides.items():
        monkeypatch.setitem(env, key, value)
    configuration = json.loads(upstream_prepare(cache, "1.37.1", revision))
    assert configuration["version"] == "1.37.1"
    assert (Path(configuration["schemas"]) / "pod-v1.json").read_text() == '{"type":"object"}\n'
    assert metadata(parent) == before
    assert all(env[key] == value for key, value in overrides.items())


def test_environment_removes_the_installed_git_local_selectors(tmp_path: Path) -> None:
    """
    Preserve isolation across the actual Git executable's advertised local environment.

    Args:
        tmp_path (Path): Existing working directory for the metadata-only Git query.

    Returns:
        None: Repository selectors disappear while unrelated configuration and input bytes remain intact.
    """
    names = fixture_git(tmp_path, "rev-parse", "--local-env-vars").splitlines()
    source = dict.fromkeys(names, "synthetic")
    source.update({"PATH": "synthetic-path", "GIT_CONFIG_KEY_7": "user.name", "GIT_CONFIG_VALUE_7": "Synthetic Fixture"})
    before = dict(source)
    result = isolated_environment(source)
    assert result == {"PATH": "synthetic-path"}
    assert source == before
