"""
Generate the versioned HTTP contract from owned record fields and explicit route semantics.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import get_type_hints
from uuid import UUID

from attrs import fields

from outsystems.models import MAX_ADJUSTMENT_DELTA, WIRE_NAMES, AdjustmentReceipt, Inventory, Order, Receipt, StockAdjustment

type Json = None | bool | int | float | str | list[Json] | dict[str, Json]
type Schema = dict[str, Json]

LOGGER = logging.getLogger(__name__)


def record_schema(model: type[Order] | type[Inventory] | type[Receipt], *, terminal: bool = False) -> Schema:
    """
    Derive a closed wire record from the canonical attrs fields and supported domain constraints.

    Args:
        model (type[Order] | type[Inventory] | type[Receipt]): Owned public record type.
        terminal (bool): Project the durable acceptance flag as its public terminal state.

    Returns:
        Schema: JSON Schema preserving public field names, exact scalar types and domain limits.

    Raises:
        ValueError: An added record field lacks an explicit schema projection.
    """
    properties: dict[str, Json] = {}
    hints = get_type_hints(model)
    for attribute in fields(model):
        name = WIRE_NAMES.get(attribute.name, attribute.name)
        kind = hints[attribute.name]
        if terminal and attribute.name == "accepted":
            properties["state"] = {"type": "string", "enum": ["complete", "rejected"]}
            continue
        if kind is UUID:
            projected: Schema = {
                "type": "string",
                "description": "A UUID accepted by Python's UUID parser; responses use its canonical hyphenated form.",
            }
        elif kind is str:
            projected = {"type": "string"}
            if attribute.validator is not None and hasattr(attribute.validator, "options"):
                projected["enum"] = list(attribute.validator.options)
        elif kind is int:
            projected = {"type": "integer", "minimum": 0}
            if attribute.name == "delta":
                projected = {
                    "type": "integer",
                    "minimum": -MAX_ADJUSTMENT_DELTA,
                    "maximum": MAX_ADJUSTMENT_DELTA,
                    "not": {"const": 0},
                }
        elif kind is bool:
            projected = {"type": "boolean"}
        else:
            raise ValueError("A public record field requires a supported schema projection")
        properties[name] = projected
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def response(description: str, schema: Schema, media_type: str = "application/json") -> Schema:
    """
    Describe one response representation without adding sample payloads or deployment endpoints.

    Args:
        description (str): Meaning of the response at its observed status.
        schema (Schema): Public body shape.
        media_type (str): Actual serialized representation.

    Returns:
        Schema: OpenAPI response object.
    """
    return {"description": description, "content": {media_type: {"schema": schema}}}


def reference(name: str) -> Schema:
    """
    Resolve an owned component through a local document reference.

    Args:
        name (str): Declared component schema name.

    Returns:
        Schema: Local JSON reference, requiring zero external retrieval.
    """
    return {"$ref": "#/components/schemas/" + name}


def contract(serving: bool = True) -> Schema:
    """
    Compose the API or collector contract using the same capability selection as the application.

    Args:
        serving (bool): True includes business routes; False selects collector operations only.

    Returns:
        Schema: Complete versioned OpenAPI document with local references.
    """
    error: Schema = {
        "type": "object",
        "properties": {"error": {"type": "string", "enum": ["invalid-work", "work-unavailable"]}},
        "required": ["error"],
        "additionalProperties": False,
    }
    readiness: Schema = {
        "type": "object",
        "properties": {"status": {"type": "string", "enum": ["live", "ready", "draining", "starting", "unavailable"]}},
        "required": ["status"],
        "additionalProperties": False,
    }
    status_properties: dict[str, Json] = {
        **{key: {"type": "boolean"} for key in ("admitting", "ready", "failed")},
        "message": {"type": "string", "enum": ["running", "draining"]},
        **{key: {"type": "integer", "minimum": 0} for key in ("inflight", "queued")},
    }
    schemas: dict[str, Json] = {
        "Error": error,
        "Readiness": readiness,
        "Status": {"type": "object", "properties": status_properties, "required": list(status_properties), "additionalProperties": False},
    }
    paths: dict[str, Json] = {
        "/healthz": {"get": {"operationId": "liveness", "responses": {"200": response("Process is alive", readiness)}}},
        "/readyz": {
            "get": {
                "operationId": "readiness",
                "responses": {
                    "200": response("Selected capability is ready", readiness),
                    "503": response("Starting, draining or a dependency failed", {"oneOf": [readiness, error]}),
                },
            }
        },
        "/readyz/read": {
            "get": {
                "operationId": "readReadiness",
                "responses": {
                    "200": response("SQL read capability is ready", readiness),
                    "503": response("Read capability is unavailable", {"oneOf": [readiness, error]}),
                },
            }
        },
        "/metrics": {
            "get": {
                "operationId": "metrics",
                "responses": {"200": response("Local Prometheus exposition", {"type": "string"}, "text/plain")},
            }
        },
        "/status": {
            "get": {"operationId": "status", "responses": {"200": response("Local owned lifecycle snapshot", reference("Status"))}}
        },
        "/openapi.json": {
            "get": {"operationId": "contract", "responses": {"200": response("This capability's versioned contract", {"type": "object"})}}
        },
    }
    if serving:
        schemas.update(
            {
                "Order": record_schema(Order),
                "StockAdjustment": record_schema(StockAdjustment),
                "Receipt": record_schema(Receipt, terminal=True),
                "AdjustmentReceipt": record_schema(AdjustmentReceipt, terminal=True),
                "Inventory": record_schema(Inventory),
                "Pending": {
                    "type": "object",
                    "properties": {"requestId": {"type": "string"}, "state": {"const": "queued"}},
                    "required": ["requestId", "state"],
                    "additionalProperties": False,
                },
            }
        )
        paths["/demo/read/items"] = {
            "get": {
                "operationId": "catalog",
                "parameters": [{"name": "fresh", "in": "query", "schema": {"type": "string"}, "description": "true bypasses the cache."}],
                "responses": {
                    "200": response("Current catalog", {"type": "array", "items": reference("Inventory")}),
                    "503": response("Dependency or admission is unavailable", error),
                    "500": response("Unexpected runtime failure", error),
                },
            }
        }
        for collection, request_name, receipt_name in (
            ("orders", "Order", "Receipt"),
            ("inventory-adjustments", "StockAdjustment", "AdjustmentReceipt"),
        ):
            request_shape = schemas[request_name]
            assert isinstance(request_shape, dict)
            queued_parts: list[Json] = [
                {key: value for key, value in request_shape.items() if key != "additionalProperties"},
                {"type": "object", "properties": {"state": {"const": "queued"}}, "required": ["state"]},
            ]
            if collection == "inventory-adjustments":
                queued_parts.append({"type": "object", "properties": {"operation": {"const": "adjust-stock"}}, "required": ["operation"]})
            queued: Schema = {"allOf": queued_parts, "unevaluatedProperties": False}
            paths["/demo/write/" + collection] = {
                "post": {
                    "operationId": "submit" + request_name,
                    "requestBody": {"required": True, "content": {"application/json": {"schema": reference(request_name)}}},
                    "responses": {
                        "202": {
                            **response("Broker acknowledged admission; poll Location for the durable result", queued),
                            "headers": {"Location": {"description": "Relative receipt route", "schema": {"type": "string"}}},
                        },
                        "400": response("Invalid strict request envelope", error),
                        "413": response("Request body exceeds 8192 bytes", error),
                        "503": response("Broker or admission is unavailable; retain the same work identity", error),
                        "500": response("Unexpected runtime failure", error),
                    },
                }
            }
            parameters: list[Json] = [{"name": "identity", "in": "path", "required": True, "schema": {"type": "string"}}]
            if collection == "orders":
                parameters.append({"name": "itemId", "in": "query", "schema": {"type": "string"}, "description": "Check the bound item."})
            paths["/demo/read/" + collection + "/{identity}"] = {
                "get": {
                    "operationId": "read" + receipt_name,
                    "parameters": parameters,
                    "responses": {
                        "200": response("Durable accepted result", reference(receipt_name)),
                        "202": response("The durable result is pending", reference("Pending")),
                        "409": response("Durable rejection or a conflicting item binding", {"oneOf": [reference(receipt_name), error]}),
                        "400": response("Invalid request identity", error),
                        "503": response("Dependency or admission is unavailable", error),
                        "500": response("Unexpected runtime failure", error),
                    },
                }
            }
    return {
        "openapi": "3.1.1",
        "info": {"title": "OutSystems HTTP API" if serving else "OutSystems collector operations", "version": "1.0.0"},
        "security": [],
        "paths": paths,
        "components": {"schemas": schemas},
    }


def main() -> None:
    """
    Regenerate one packaged contract through the same deterministic model projection as tests.

    Returns:
        None: The selected JSON resource is replaced, with operational logging on stderr.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=("api", "collector"), required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.info("HTTP contract generation started: role=%s", args.role)
    destination = Path(__file__).with_name("openapi-" + args.role + ".json")
    destination.write_text(json.dumps(contract(args.role == "api"), indent=2) + "\n")
    LOGGER.info("HTTP contract generation completed: role=%s", args.role)


if __name__ == "__main__":
    main()
