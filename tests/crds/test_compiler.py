"""
Check source preservation, ownership, context and bounded CRD chart composition.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from scripts.crds.cli import write_generation
from scripts.crds.compiler import compile_sources, digest
from scripts.crds.exceptions import CompilationError
from scripts.crds.parsing import documents
from scripts.crds.records import RenderedSource, Source


def source() -> RenderedSource:
    """
    Build one structural synthetic CRD with a versioned schema.

    Returns:
        RenderedSource: Complete caller-owned source and synthetic license bytes.
    """
    license_bytes = b"Synthetic license fixture\n"
    pinned = Source(
        "example",
        "1.0.0",
        "https://charts.example.invalid",
        "a" * 64,
        "https://raw.githubusercontent.com/example/LICENSE",
        digest(license_bytes),
        {},
    )
    document = {
        "apiVersion": "apiextensions.k8s.io/v1",
        "kind": "CustomResourceDefinition",
        "metadata": {"name": "examples.example.invalid"},
        "spec": {
            "group": "example.invalid",
            "scope": "Namespaced",
            "names": {"plural": "examples", "kind": "Example"},
            "versions": [
                {
                    "name": "v1",
                    "served": True,
                    "storage": True,
                    "schema": {"openAPIV3Schema": {"type": "object", "properties": {"spec": {"type": "object"}}}},
                }
            ],
        },
    }
    return RenderedSource(pinned, (document,), license_bytes)


def test_compilation_is_deterministic_and_preserves_its_source() -> None:
    """
    Recompile independent copies and compare exact outputs while checking the caller's original data.

    Returns:
        None: New retained manifests, schema identities and sizing evidence remain deterministic.
    """
    original = source()
    before = deepcopy(original)
    first = compile_sources((original,), "platform-system", "controllers", "b" * 64)
    second = compile_sources((deepcopy(original),), "platform-system", "controllers", "b" * 64)
    assert original == before
    assert first == second
    assert first.receipt.resource_schemas.keys() == {"example.invalid/v1/Example"}
    assert 0 < first.receipt.charts[0].payload_proxy_bytes < 768_000
    assert first.receipt.charts[0].directory + "/LICENSE" in first.files
    retained = documents(first.files["files/crds.yaml"])[0]
    assert isinstance(retained, dict)
    assert retained["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep"
    original_document = original.documents[0]
    assert isinstance(original_document, dict)
    assert "annotations" not in original_document["metadata"]


@pytest.mark.parametrize("problem", ["duplicate", "license", "budget", "namespace", "controller"])
def test_compilation_rejects_ambiguous_or_unbounded_inputs(problem: str) -> None:
    """
    Reject independently corrupted ownership, source or runtime context.

    Args:
        problem (str): Selected independent admission counterexample.

    Returns:
        None: The compiler produces a diagnostic instead of partial output.
    """
    rendered = source()
    sources = (rendered, rendered) if problem == "duplicate" else (rendered,)
    if problem == "license":
        sources = (RenderedSource(rendered.source, rendered.documents, b"Different synthetic bytes"),)
    with pytest.raises(CompilationError):
        compile_sources(
            sources,
            "../escape" if problem == "namespace" else "platform-system",
            "Bad Release" if problem == "controller" else "controllers",
            "b" * 64,
            payload_budget=1 if problem == "budget" else 768_000,
        )


def test_yaml12_preserves_operator_and_string_scalar_meanings() -> None:
    """
    Exercise the scalar combination that failed on the real upstream CRD preflight.

    Returns:
        None: Equals, on and off stay textual while boolean and numeric scalars retain their types.
    """
    assert documents(b"enum: [=, on, off, true, 052]\n") == ({"enum": ["=", "on", "off", True, 52]},)


def test_unknown_yaml_tags_remain_rejected() -> None:
    """
    Keep the standard scalar adapter separate from arbitrary object construction.

    Returns:
        None: A caller-defined YAML tag stays outside the safe parser domain.
    """
    with pytest.raises(CompilationError):
        documents(b"object: !arbitrary example\n")


def test_output_resumes_only_missing_owned_files(tmp_path: Path) -> None:
    """
    Repair an interrupted generation while retaining exact compiled bytes and inventory.

    Args:
        tmp_path (Path): Isolated compiler-owned generation.

    Returns:
        None: A missing template is restored and the complete generation stays deterministic.
    """
    artifacts = compile_sources((source(),), "platform-system", "controllers", "b" * 64)
    write_generation(tmp_path, artifacts)
    (tmp_path / artifacts.receipt.charts[0].directory / "templates/definitions.yaml").unlink()
    write_generation(tmp_path, artifacts)
    assert {path.relative_to(tmp_path).as_posix(): path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == artifacts.files


@pytest.mark.parametrize("problem", ["extra", "changed", "symlink"])
def test_output_rejects_unchecked_chart_inputs(tmp_path: Path, problem: str) -> None:
    """
    Reject extra templates, changed known bytes and symbolic links before output repair.

    Args:
        tmp_path (Path): Isolated compiler-owned generation.
        problem (str): Independent output-integrity corruption.

    Returns:
        None: The corrupted generation remains unchanged after its admission failure.
    """
    artifacts = compile_sources((source(),), "platform-system", "controllers", "b" * 64)
    write_generation(tmp_path, artifacts)
    template = tmp_path / artifacts.receipt.charts[0].directory / "templates/definitions.yaml"
    if problem == "extra":
        template.with_name("extra.yaml").write_text("kind: ConfigMap\n")
    elif problem == "changed":
        template.write_text("Changed unchecked template\n")
    else:
        template.unlink()
        template.symlink_to(tmp_path / "files/crds.yaml")
    with pytest.raises(CompilationError):
        write_generation(tmp_path, artifacts)
