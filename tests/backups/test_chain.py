"""
Exercise interruption recovery, exact LSN progress and restore preflight with deterministic adapters.
"""

from __future__ import annotations

from pathlib import Path
from threading import Event
from uuid import UUID

import pytest
from attrs import evolve
from hypothesis import given
from hypothesis import strategies as st
from outsystems.backups.manager import chain, dump, restore
from outsystems.backups.models import Header, Manifest
from outsystems.exceptions import BackupError

from tests.backups.support import SqlFixture, StoreFixture, settings


@pytest.mark.parametrize("failure", ["upload", "commit"])
def test_interruption_resumes_same_native_file(tmp_path: Path, failure: str) -> None:
    """
    Retain the same native file after log-truncation-sensitive publication failures.

    Args:
        tmp_path (Path): Isolated persistent staging.
        failure (str): Upload or final checkpoint failure.

    Returns:
        None: Retry publishes once without issuing another native backup.
    """
    sql, store, cancel = SqlFixture(), StoreFixture(), Event()
    store.fail_upload = failure == "upload"
    store.fail_commit = failure == "commit"
    with pytest.raises(BackupError):
        dump(settings(tmp_path), sql, store, cancel)
    assert store.current.pending is not None and len(list(tmp_path.glob("*.native"))) == 1
    store.fail_upload = store.fail_commit = False
    selected = dump(settings(tmp_path), sql, store, cancel)
    assert sql.captures == 1 and len(store.manifests) == 1
    assert store.current.latest == selected and store.current.pending is None
    assert list(tmp_path.iterdir()) == []


def test_full_then_incremental_restore(tmp_path: Path) -> None:
    """
    Publish disjoint logical progress and restore the complete ordered chain.

    Args:
        tmp_path (Path): Test-owned staging.

    Returns:
        None: One full and two increments are verified before one recovery.
    """
    sql, store, cancel = SqlFixture(), StoreFixture(), Event()
    selected = ""
    for _ in range(3):
        selected = dump(settings(tmp_path), sql, store, cancel)
    items = chain(store, selected)
    assert [item.header.kind for item in items] == ["full", "log", "log"]
    assert [item.header.last for item in items] == ["200", "300", "400"]
    assert restore(settings(tmp_path), sql, store, selected, "outsystems", True, cancel) == 3
    assert sql.restores == 3 and sql.recoveries == 1 and list(tmp_path.iterdir()) == []


def test_gap_preserves_predecessor_and_spool(tmp_path: Path) -> None:
    """
    Refuse a missing log interval before advancing the cloud cursor.

    Args:
        tmp_path (Path): Test-owned staging.

    Returns:
        None: The earlier archive remains the latest committed recovery point.
    """
    sql, store, cancel = SqlFixture(), StoreFixture(), Event()
    baseline = dump(settings(tmp_path), sql, store, cancel)
    sql.gap = True
    with pytest.raises(BackupError, match="gap"):
        dump(settings(tmp_path), sql, store, cancel)
    assert store.current.latest == baseline and len(store.manifests) == 1
    assert len(list(tmp_path.glob("*.native"))) == 1


def test_corruption_precedes_live_database_mutation(tmp_path: Path) -> None:
    """
    Verify every download before applying any native restore operation.

    Args:
        tmp_path (Path): Test-owned staging.

    Returns:
        None: The original live target remains untouched after corrupt archive rejection.
    """
    sql, store, cancel = SqlFixture(), StoreFixture(), Event()
    selected = dump(settings(tmp_path), sql, store, cancel)
    store.corrupt = True
    with pytest.raises(BackupError, match="corruption"):
        restore(settings(tmp_path), sql, store, selected, "outsystems", True, cancel)
    assert sql.restores == sql.recoveries == 0 and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("confirm,replace", [("other", True), ("outsystems", False)])
def test_restore_requires_explicit_target_admission(tmp_path: Path, confirm: str, replace: bool) -> None:
    """
    Reject ambiguous or unapproved live replacements before accessing dependencies.

    Args:
        tmp_path (Path): Test-owned staging.
        confirm (str): Operator-provided target name.
        replace (bool): Existing-data replacement approval.

    Returns:
        None: SQL ownership and mutation remain untouched.
    """
    sql = SqlFixture()
    with pytest.raises(BackupError, match="explicit"):
        restore(settings(tmp_path), sql, StoreFixture(), "selected", confirm, replace, Event())
    assert sql.locks == sql.restores == 0


@given(first=st.integers(1, 10**24), width=st.integers(2, 10**6), overlap=st.integers(0, 1000))
def test_log_coverage_admits_physical_overlap(first: int, width: int, overlap: int) -> None:
    """
    Preserve exact large LSN arithmetic while admitting required physical overlap.

    Args:
        first (int): Baseline first LSN.
        width (int): Positive initial range width.
        overlap (int): Physical prefix retained by SQL Server.

    Returns:
        None: Logical advancement validates and repeated boundaries fail.
    """
    header = Header("synthetic", str(UUID(int=1)), str(UUID(int=2)), "full", str(first), str(first + width), "1", str(UUID(int=3)))
    baseline = Manifest(1, 0, None, "database/archives/base", header, "a" * 64, 1)
    next_header = evolve(header, kind="log", first=str(max(0, first + width - overlap)), last=str(first + width + 1))
    value = Manifest(1, 1, "database/manifests/base", "database/archives/log", next_header, "b" * 64, 1)
    value.validate(baseline)
    with pytest.raises(BackupError):
        evolve(value, header=evolve(next_header, last=header.last)).validate(baseline)


def test_empty_restore_selection_is_rejected() -> None:
    """
    Require at least one immutable manifest before admitting a restore sequence.

    Returns:
        None: An empty selection fails before reaching native recovery.
    """
    with pytest.raises(BackupError, match="manifest"):
        chain(StoreFixture(), "")


@pytest.mark.parametrize("action", ["inspect", "prepare"])
def test_configuration_requires_only_selected_dependencies(action: str) -> None:
    """
    Keep chain inspection independent of SQL credentials and preparation independent of GCS.

    Args:
        action (str): Selected lightweight recovery command.

    Returns:
        None: Only the selected dependency's required values are admitted.
    """
    from outsystems.backups.configuration import BackupSettings

    source = (
        {"OUTSYSTEMS_BACKUP_BUCKET": "synthetic-archives"}
        if action == "inspect"
        else {"SQL_SERVER": "synthetic.invalid", "SQL_PASSWORD": "synthetic-only"}
    )
    assert BackupSettings.read(source, action).database == "outsystems"
