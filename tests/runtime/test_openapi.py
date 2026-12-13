"""
Verify packaged OpenAPI freshness, actual route inventory and measured response representations.
"""

from __future__ import annotations

import json
import re
from http import HTTPStatus
from importlib.resources import files
from uuid import UUID

import pytest
from jsonschema import Draft202012Validator, ValidationError
from openapi_spec_validator import validate
from outsystems.cache import DragonflyCache
from outsystems.models import MAX_ADJUSTMENT_DELTA, AdjustmentReceipt, Receipt
from outsystems.openapi import Json, Schema, contract
from outsystems.service import ApiBuilder, Status
from referencing import Registry

from tests.runtime.support import MemoryCache, MemoryPublisher, MemoryStore

IDENTITY = "8dd3130d-e6cf-488b-98e6-b4e65420ef34"


def object_value(value: Json) -> Schema:
    """
    Narrow a reviewed generated OpenAPI object before indexing nested fields.

    Args:
        value (Json): Value in the generated contract.

    Returns:
        Schema: Object-valued component.
    """
    assert isinstance(value, dict)
    return value


def check_response(document: Schema, path: str, method: str, status: int, body: object) -> None:
    """
    Validate a real response against its exact operation and status with offline references.

    Args:
        document (Schema): Versioned capability contract.
        path (str): OpenAPI route template.
        method (str): Lowercase declared HTTP operation.
        status (int): Actual response status.
        body (object): Decoded response JSON.

    Returns:
        None: The body satisfies its declared response schema.
    """
    operation = object_value(object_value(object_value(document["paths"])[path])[method])
    declaration = object_value(object_value(operation["responses"])[str(status)])
    content = object_value(declaration["content"])
    schema = object_value(object_value(content["application/json"])["schema"])
    Draft202012Validator({**schema, "components": document["components"]}, registry=Registry()).validate(body)


@pytest.mark.parametrize("serving", [True, False])
def test_packaged_contract_matches_actual_capability_routes(serving: bool) -> None:
    """
    Check the actual API and collector independently against their shipped OpenAPI resources.

    Args:
        serving (bool): Business API or operational-only collector surface.

    Returns:
        None: Schema validity, generated freshness and exact route/method membership all hold.
    """
    name = "openapi-api.json" if serving else "openapi-collector.json"
    resource = files("outsystems").joinpath(name).read_text()
    document = contract(serving)
    validate(document)
    assert json.loads(resource) == document
    app = ApiBuilder(MemoryStore(), MemoryPublisher(), DragonflyCache(MemoryCache(), 2), Status()).build(serving)
    observed = {
        (re.sub(r"<([^>]+)>", r"{\1}", rule.rule), method.lower())
        for rule in app.url_map.iter_rules()
        for method in rule.methods or ()
        if method not in {"HEAD", "OPTIONS"}
    }
    expected = {(path, method) for path, operations in object_value(document["paths"]).items() for method in object_value(operations)}
    assert observed == expected
    with app.test_client() as client:
        assert client.get("/openapi.json").json == document
        for path in ("/healthz", "/readyz", "/readyz/read", "/status"):
            response = client.get(path)
            check_response(document, path, "get", response.status_code, response.json)
        assert client.get("/metrics").mimetype == "text/plain"


@pytest.mark.parametrize("adjustment", [False, True])
def test_business_contract_covers_admission_pending_and_terminal_results(adjustment: bool) -> None:
    """
    Follow real routes through acknowledgment, pending evidence, terminal decisions and refusals.

    Args:
        adjustment (bool): Order decrement or signed inventory correction.

    Returns:
        None: Every actual response retains its declared body and HTTP status meaning.
    """
    store, publisher, status = MemoryStore(), MemoryPublisher(), Status()
    app = ApiBuilder(store, publisher, DragonflyCache(MemoryCache(), 2), status).build()
    document = contract()
    collection = "inventory-adjustments" if adjustment else "orders"
    submit_path = "/demo/write/" + collection
    receipt_path = "/demo/read/" + collection + "/{identity}"
    body = {"requestId": IDENTITY, "itemId": "airwave", **({"delta": -1} if adjustment else {})}
    with app.test_client() as client:
        submitted = client.post(submit_path, json=body)
        assert submitted.status_code == HTTPStatus.ACCEPTED
        check_response(document, submit_path, "post", submitted.status_code, submitted.json)
        pending = client.get(receipt_path.replace("{identity}", IDENTITY))
        check_response(document, receipt_path, "get", pending.status_code, pending.json)
        for accepted in (True, False):
            store.receipts[UUID(IDENTITY)] = (
                AdjustmentReceipt(UUID(IDENTITY), "airwave", accepted, 11, -1)
                if adjustment
                else Receipt(UUID(IDENTITY), "airwave", accepted, 11)
            )
            terminal = client.get(receipt_path.replace("{identity}", IDENTITY))
            assert terminal.status_code == (HTTPStatus.OK if accepted else HTTPStatus.CONFLICT)
            check_response(document, receipt_path, "get", terminal.status_code, terminal.json)
        for invalid in ({}, {**body, "extra": True}):
            rejected = client.post(submit_path, json=invalid)
            assert rejected.status_code == HTTPStatus.BAD_REQUEST
            check_response(document, submit_path, "post", rejected.status_code, rejected.json)
        oversized = client.post(submit_path, data="x" * 8193)
        assert oversized.status_code == HTTPStatus.CONTENT_TOO_LARGE
        check_response(document, submit_path, "post", oversized.status_code, oversized.json)
        publisher.available = False
        unavailable = client.post(submit_path, json=body)
        assert unavailable.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        check_response(document, submit_path, "post", unavailable.status_code, unavailable.json)


@pytest.mark.parametrize("delta", [-MAX_ADJUSTMENT_DELTA, -1, 1, MAX_ADJUSTMENT_DELTA, 0, True, MAX_ADJUSTMENT_DELTA + 1])
def test_adjustment_schema_uses_the_same_owned_bounds_as_runtime(delta: int) -> None:
    """
    Compare schema admission with the actual parser at valid and invalid adjustment boundaries.

    Args:
        delta (int): Synthetic correction, including a boolean numeric-subclass counterexample.

    Returns:
        None: The schema and route agree on signed limits, zero and boolean rejection.
    """
    document = contract()
    components = object_value(object_value(document["components"])["schemas"])
    schema = object_value(components["StockAdjustment"])
    body = {"requestId": IDENTITY, "itemId": "airwave", "delta": delta}
    validator = Draft202012Validator(schema, registry=Registry())
    expected = type(delta) is int and delta != 0 and abs(delta) <= MAX_ADJUSTMENT_DELTA
    if expected:
        validator.validate(body)
    else:
        with pytest.raises(ValidationError):
            validator.validate(body)
    app = ApiBuilder(MemoryStore(), MemoryPublisher(), DragonflyCache(MemoryCache(), 2), Status()).build()
    with app.test_client() as client:
        assert client.post("/demo/write/inventory-adjustments", json=body).status_code == (
            HTTPStatus.ACCEPTED if expected else HTTPStatus.BAD_REQUEST
        )
