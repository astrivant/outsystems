"""
Read safe YAML 1.2 while retaining the standard scalar used by CRD operator enums.
"""

from __future__ import annotations

from ruamel.yaml import YAML
from ruamel.yaml.constructor import SafeConstructor
from ruamel.yaml.error import YAMLError
from ruamel.yaml.nodes import ScalarNode

from scripts.crds.exceptions import CompilationError


class ScalarConstructor(SafeConstructor):
    """
    Keep the standard equals scalar textual without enabling arbitrary tagged objects.
    """

    def construct_value(self, node: ScalarNode) -> str:
        """
        Decode the standard scalar tag through the safe scalar implementation.

        Args:
            node (ScalarNode): Tagged scalar supplied by the YAML resolver.

        Returns:
            str: Original scalar text, including the equals operator.
        """
        return str(self.construct_scalar(node))


ScalarConstructor.add_constructor("tag:yaml.org,2002:value", ScalarConstructor.construct_value)


def documents(content: bytes) -> tuple[object, ...]:
    """
    Parse complete YAML documents using one call-owned safe constructor.

    Args:
        content (bytes): Public chart rendering in UTF-8.

    Returns:
        tuple[object, ...]: Decoded documents with YAML 1.2 scalar semantics.

    Raises:
        CompilationError: Syntax or custom tags leave the safe YAML source domain.
    """
    reader = YAML(typ="safe", pure=True)
    reader.version = (1, 2)
    reader.Constructor = ScalarConstructor
    try:
        return tuple(reader.load_all(content))
    except YAMLError:
        raise CompilationError("Public YAML source has invalid syntax or an unsupported tag") from None
