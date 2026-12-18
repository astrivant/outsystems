"""
Define finite load-profile domains and pure strong/weak work transformations.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from attrs import frozen
from cattrs import Converter
from cattrs.errors import BaseValidationError


@frozen
class StageReport:
    """
    Retain one measured stage and its explicit scaling and SLO decisions.

    Attributes:
        stage (str): Profile-owned stage name.
        started_at_unix (float): Observed wall-clock start in seconds since the epoch.
        ended_at_unix (float): Observed wall-clock completion in seconds since the epoch.
        scheduled (int): Planned units including locally shed units.
        seconds (float): Measured monotonic execution duration.
        p95_seconds (float | None): Observed admitted-work tail latency, or absent evidence.
        counts (dict[str, int]): Bounded terminal outcome counts.
        sampled_capacity (tuple[float | None, ...]): Capacity observations with missing evidence explicit.
        valid_scaling (bool): The observed resources match the declared comparison.
        slo_pass (bool): The measured outcomes satisfy the profile's acceptance limits.
    """

    stage: str
    started_at_unix: float
    ended_at_unix: float
    scheduled: int
    seconds: float
    p95_seconds: float | None
    counts: dict[str, int]
    sampled_capacity: tuple[float | None, ...]
    valid_scaling: bool
    slo_pass: bool


@frozen
class RunReport:
    """
    Bind a complete aggregate study receipt to its workload and comparison coordinates.

    Attributes:
        version (int): Public report schema version.
        run_id (str): Unique measured-run identity.
        profile_sha (str): Canonical workload digest.
        profile (str): Profile-owned public name.
        kind (str): Strong, weak or elastic comparison.
        capacity (int): Declared resource coordinate.
        comparison (dict[str, str]): Bounded service, controller, trial and client labels.
        client (str): Async or threaded public-client implementation.
        seed (int): Reproducible workload-shape input.
        stages (tuple[StageReport, ...]): Ordered observed stages.
    """

    version: int
    run_id: str
    profile_sha: str
    profile: str
    kind: str
    capacity: int
    comparison: dict[str, str]
    client: str
    seed: int
    stages: tuple[StageReport, ...]


def exact(value: object, kind: type[object]) -> object:
    """
    Reject coercion at the external profile boundary.

    Args:
        value (object): Decoded JSON value.
        kind (type[object]): Exact expected primitive type.

    Returns:
        object: Validated primitive of the exact requested type.

    Raises:
        ValueError: The primitive has another type or a nonfinite value.
    """
    if type(value) is not kind or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError("Profile fields require their declared finite primitive types")
    if isinstance(value, kind):
        return value
    raise ValueError("Unsupported primitive")


@frozen
class Stage:
    """
    Describe one closed-loop or scheduled open-loop traffic stage.

    Attributes:
        name (str): Bounded stage identifier.
        requests (int): Scheduled work units at one capacity unit.
        concurrency (int): Owned active-work ceiling at one capacity unit.
        rate (int): Offered work units per second; zero selects closed-loop saturation.
        read_fraction (float): Catalog-read probability; writes are positive stock corrections.
        fresh_reads (bool): True bypasses cache for SQL-capacity comparisons.
        write_kind (str): Positive corrections or inventory-consuming orders.
    """

    name: str
    requests: int
    concurrency: int
    rate: int
    read_fraction: float
    fresh_reads: bool = True
    write_kind: str = "corrections"

    def __attrs_post_init__(self) -> None:
        """
        Bound memory, active requests and external profile labels.

        Returns:
            None: The stage lies in its supported domain.

        Raises:
            ValueError: A name or work/rate/concurrency bound is invalid.
        """
        if (
            self.write_kind not in {"orders", "corrections"}
            or type(self.requests) is not int
            or type(self.concurrency) is not int
            or type(self.rate) is not int
            or type(self.fresh_reads) is not bool
            or not math.isfinite(self.read_fraction)
            or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", self.name)
            or not 1 <= self.requests <= 100000
            or not 1 <= self.concurrency <= 256
            or not 0 <= self.rate <= 10000
            or not 0 <= self.read_fraction <= 1
        ):
            raise ValueError("Invalid bounded load stage")


@frozen
class Profile:
    """
    Keep the experimental question, workload and acceptance criteria together.

    Attributes:
        name (str): Stable public profile identity.
        question (str): Question answered by the measurements.
        kind (str): Strong, weak or elastic comparison.
        requirements (tuple[str, ...]): Explicit original behavior exercised.
        stages (tuple[Stage, ...]): Ordered traffic phases.
        max_failure_fraction (float): Error/shedding fraction allowed by acceptance.
        max_p95_seconds (float): Client work-latency acceptance bound.
    """

    name: str
    question: str
    kind: str
    requirements: tuple[str, ...]
    stages: tuple[Stage, ...]
    max_failure_fraction: float = 0.01
    max_p95_seconds: float = 1.0

    def __attrs_post_init__(self) -> None:
        """
        Reject ambiguous stage identities and excessive study work.

        Returns:
            None: The profile has a bounded reproducible interpretation.

        Raises:
            ValueError: Kind, counts, identities or acceptance bounds are invalid.
        """
        if (
            not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", self.name)
            or self.kind not in {"strong", "weak", "elastic"}
            or not 1 <= len(self.stages) <= 16
            or len({s.name for s in self.stages}) != len(self.stages)
            or sum(s.requests for s in self.stages) > 100000
            or not self.question
            or not self.requirements
            or not 0 <= self.max_failure_fraction <= 1
            or not 0 < self.max_p95_seconds <= 120
        ):
            raise ValueError("Invalid experimental profile")

    def digest(self) -> str:
        """
        Bind comparison groups to identical workload and acceptance inputs.

        Returns:
            str: SHA-256 of canonical profile JSON.
        """
        return hashlib.sha256(json.dumps(codec.unstructure(self), sort_keys=True).encode()).hexdigest()


def scaled(stage: Stage, kind: str, capacity: int) -> Stage:
    """
    Hold total work fixed for strong scaling and work per capacity fixed for weak scaling.

    Args:
        stage (Stage): Immutable source phase.
        kind (str): Profile comparison kind.
        capacity (int): Declared capacity units, verified through Prometheus for scaling studies.

    Returns:
        Stage: Transformed finite phase; caller-owned inputs stay unchanged.

    Raises:
        ValueError: Capacity or the transformed execution budget is invalid.
    """
    if type(capacity) is not int or not 1 <= capacity <= 16 or kind not in {"strong", "weak", "elastic"}:
        raise ValueError("Capacity requires 1-16 explicit units and a supported comparison")
    factor = capacity if kind == "weak" else 1
    return Stage(
        stage.name,
        stage.requests * factor,
        stage.concurrency * factor,
        stage.rate * factor,
        stage.read_fraction,
        stage.fresh_reads,
        stage.write_kind,
    )


codec = Converter(forbid_extra_keys=True)
for primitive in (bool, int, float, str):
    codec.register_structure_hook(primitive, exact)


def read_profile(path: Path) -> Profile:
    """
    Read one bounded explicitly selected profile before opening transports.

    Args:
        path (Path): Local or mounted JSON profile.

    Returns:
        Profile: Validated immutable profile.

    Raises:
        ValueError: JSON, schema, primitive types or file size is invalid.
    """
    if path.stat().st_size > 65536:
        raise ValueError("A load profile exceeds 64 KiB")
    try:
        decoded: object = json.loads(path.read_text())
        if not isinstance(decoded, dict) or type(decoded.get("requirements")) is not list or type(decoded.get("stages")) is not list:
            raise ValueError("Profile requirements and stages require JSON arrays")
        return codec.structure(decoded, Profile)
    except (BaseValidationError, json.JSONDecodeError) as error:
        raise ValueError("The load profile requires its declared finite schema") from error
