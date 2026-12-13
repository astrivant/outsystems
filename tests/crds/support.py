"""
Provide independently owned synthetic structural CRD inputs.
"""

from __future__ import annotations

from scripts.crds.compiler import digest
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
