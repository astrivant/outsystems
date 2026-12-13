"""
Verify native CRD packaging preserves validation while bounding chart storage and write ownership.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from scripts.crds.compiler import compile_sources, mapping
from scripts.crds.exceptions import CompilationError
from scripts.crds.packaging import chart_files, compact_schema, synchronize_chart
from scripts.crds.parsing import documents
from scripts.crds.records import RenderedSource
from tests.crds.support import source


@given(st.text(max_size=100), st.sampled_from(["description", "ordinary", "type"]))
def test_compaction_preserves_named_properties_and_validation(description: str, name: str) -> None:
    """
    Keep property names and data intact even when they coincide with schema keywords.

    Args:
        description (str): Generated documentation annotation and enum data.
        name (str): A property whose name can match a schema keyword.

    Returns:
        None: Only annotation positions are projected, preserving input ownership and idempotence.
    """
    schema = {
        "type": "object",
        "description": description,
        "properties": {name: {"type": "string", "description": description, "enum": [description]}},
        "required": [name],
        "additionalProperties": False,
        "x-kubernetes-validations": [{"rule": "self.size() > 0", "message": description}],
    }
    original = deepcopy(schema)
    expected = deepcopy(schema)
    del expected["description"]
    child = mapping(mapping(expected["properties"])[name])
    del child["description"]
    expected["properties"] = {name: child}
    assert compact_schema(schema) == expected
    assert schema == original
    assert compact_schema(expected) == expected


def test_native_chart_projection_and_exact_refresh(tmp_path: Path) -> None:
    """
    Bind shipped files to complete source hashes, licenses and the canonical definition inventory.

    Args:
        tmp_path (Path): Existing synthetic chart root.

    Returns:
        None: Native definitions validate, ordinary files refresh and stale/extra paths fail visibly.
    """
    rendered = source()
    artifacts = compile_sources((rendered,), "platform-system", "controllers", "a" * 64)
    files = chart_files(artifacts, (rendered,))
    assert "crds/examples.example.invalid.yaml" in files
    assert files["LICENSES/example/LICENSE"] == rendered.license
    native = mapping(documents(files["crds/examples.example.invalid.yaml"])[0])
    assert mapping(native["spec"])["group"] == "example.invalid"
    (tmp_path / "Chart.yaml").write_text("apiVersion: v2\nname: fixture\nversion: 0.1.0\n")
    synchronize_chart(tmp_path, files, False)
    synchronize_chart(tmp_path, files, True)
    (tmp_path / "crds/examples.example.invalid.yaml").write_text("stale")
    with pytest.raises(CompilationError):
        synchronize_chart(tmp_path, files, True)
    synchronize_chart(tmp_path, files, False)
    (tmp_path / "crds/extra.yaml").write_text("unexpected")
    with pytest.raises(CompilationError):
        synchronize_chart(tmp_path, files, False)
    with pytest.raises(CompilationError):
        chart_files(artifacts, (rendered,), budget=1)


def test_namespace_bound_conversion_retains_separate_bootstrap() -> None:
    """
    Reject namespace-dependent webhooks in Helm's literal native-definition path.

    Returns:
        None: A source requiring namespace templating produces an explicit diagnostic.
    """
    original = source()
    document = deepcopy(mapping(original.documents[0]))
    spec = mapping(document["spec"])
    spec["conversion"] = {"strategy": "Webhook"}
    document["spec"] = spec
    rendered = RenderedSource(original.source, (document,), original.license)
    artifacts = compile_sources((rendered,), "platform-system", "controllers", "a" * 64)
    with pytest.raises(CompilationError, match="namespace-neutral"):
        chart_files(artifacts, (rendered,))
