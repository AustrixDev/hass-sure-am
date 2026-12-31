"""Check the invented answers against the OpenAPI description of Sure.

The description belongs to Sure and is not part of this repository. Set
SURE_OPENAPI to the path of docs/api/openapi.yaml to run these tests.
"""

import os
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from . import payloads

SPEC = os.environ.get("SURE_OPENAPI")

pytestmark = pytest.mark.skipif(not SPEC, reason="SURE_OPENAPI is not set")


def _to_json_schema(node: Any) -> Any:
    """Convert `nullable` of OpenAPI 3.0, which JSON Schema does not know."""
    if isinstance(node, list):
        return [_to_json_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    schema = {key: _to_json_schema(value) for key, value in node.items()}
    if schema.pop("nullable", False) is True:
        return {"anyOf": [schema, {"type": "null"}]}
    return schema


@pytest.fixture(scope="module")
def components() -> Any:
    """Return the schemas of the description, which is slow to parse."""
    spec = yaml.safe_load(Path(SPEC or "").read_text("utf-8"))
    return _to_json_schema(spec["components"])


# /usage is missing in the description of Sure.
@pytest.mark.parametrize(
    ("name", "answer"),
    [
        ("Version", payloads.VERSION),
        ("FamilySettings", payloads.FAMILY),
        ("BalanceSheet", payloads.BALANCE_SHEET),
        ("AccountCollection", payloads.accounts_page([payloads.account(1)])),
        ("CashFlow", payloads.CASH_FLOW),
        ("ProviderConnectionCollection", payloads.PROVIDER_CONNECTIONS),
    ],
)
def test_payload(components: Any, name: str, answer: dict[str, Any]) -> None:
    """The answer is valid, and it has no property that Sure does not describe."""
    schema = {"$ref": f"#/components/schemas/{name}", "components": components}
    jsonschema.validate(answer, schema)
    assert answer.keys() <= components["schemas"][name]["properties"].keys()
