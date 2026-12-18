"""
Verify every shipped load profile and reject malformed experimental declarations.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from outsystems.benchmark.models import read_profile, scaled

ROOT = Path(__file__).resolve().parents[2]


def test_all_chart_profiles_have_questions_and_bounded_execution() -> None:
    """
    Exercise all shipped strong, weak, pressure and cyclical definitions through the real parser.

    Returns:
        None: Profiles retain distinct questions and valid one/two/four capacity points.
    """
    paths = sorted((ROOT / "helm/outsystems/files/load").glob("*.json"))
    assert len(paths) == 12
    for path in paths:
        profile = read_profile(path)
        assert profile.name == path.stem
        assert profile.question.endswith("?")
        assert len(profile.digest()) == 64
        for capacity in (1, 2, 4):
            assert sum(scaled(s, profile.kind, capacity).requests for s in profile.stages) <= 100000
    assert read_profile(ROOT / "helm/outsystems/files/load/traffic-cycle.json").stages[-1].name == "cycle-2-phase-5"


@pytest.mark.parametrize("value", [True, "4", 4.5, None])
def test_profile_counts_reject_ambiguous_primitives(tmp_path: Path, value: object) -> None:
    """
    Reject coercion before allocating workers or admitting any remote requests.

    Args:
        tmp_path (Path): Isolated malformed profile file.
        value (object): Invalid exact work-count primitive.

    Returns:
        None: The parser reports a domain failure.
    """
    source = json.loads((ROOT / "helm/outsystems/files/load/smoke.json").read_text())
    source["stages"][0]["requests"] = value
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(source))
    with pytest.raises(ValueError):
        read_profile(path)


def test_report_coordinates_have_one_owner(tmp_path: Path) -> None:
    """
    Keep a retry or concurrent Job from silently replacing an existing study point.

    Args:
        tmp_path (Path): Owned report and claim paths.

    Returns:
        None: A second claim fails and preserves the first owner's marker.
    """
    from outsystems.benchmark.runtime import reserve_report

    path = tmp_path / "trial.json"
    reserve_report(path)
    with pytest.raises(FileExistsError):
        reserve_report(path)
    assert path.with_suffix(".json.claim").read_text() == "reserved\n"


@pytest.mark.parametrize("field,value", [("requirements", "demo"), ("requirements", {"demo": True}), ("stages", "demo")])
def test_profile_array_fields_reject_other_container_types(tmp_path: Path, field: str, value: object) -> None:
    """
    Keep JSON arrays distinct from iterable strings and objects at the profile boundary.

    Args:
        tmp_path (Path): Owned malformed profile location.
        field (str): Array-valued public profile field.
        value (object): Wrong wire container type.

    Returns:
        None: Invalid container types fail before worker or traffic allocation.
    """
    source = json.loads((ROOT / "helm/outsystems/files/load/smoke.json").read_text())
    source[field] = value
    path = tmp_path / "invalid-container.json"
    path.write_text(json.dumps(source))
    with pytest.raises(ValueError):
        read_profile(path)
