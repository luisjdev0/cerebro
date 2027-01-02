"""The API reference of the documentation site is read from the services' OpenAPI documents.

Its English texts live in the code; the Spanish ones in the portal, keyed by service and
operationId or `Schema.field`. This fails when an endpoint, parameter or request field has no text
in either language, and when the Spanish file keeps a text for something that no longer exists.
"""

from __future__ import annotations

import importlib
import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
SPANISH = ROOT / "packages/cerebro-portal/content/docs/es/api-reference.json"
SERVICES = ("memory", "docs", "flows", "planner", "hooks", "calendar", "auth")
METHODS = ("get", "post", "put", "patch", "delete")

pytestmark = pytest.mark.skipif(not SPANISH.exists(), reason="repo checkout not available")


@cache
def described(service: str) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """What the service's OpenAPI document says, and what of it lacks an English text."""
    module = pytest.importorskip(f"cerebro_{service}.api")
    spec: dict[str, Any] = module.create_app().openapi()
    keys: dict[str, str] = {}
    fields: dict[str, str] = {}
    undocumented: dict[str, str] = {}
    for path, methods in spec["paths"].items():
        for method in METHODS:
            operation = methods.get(method)
            if operation is None:
                continue
            key = operation["operationId"]
            where = f"{method.upper()} {path}"
            if not (operation.get("summary") and operation.get("description") and operation.get("tags")):
                undocumented[key] = where
            for tag in operation.get("tags", []):
                keys[f"tags.{tag}"] = where
            keys[f"operations.{key}.summary"] = keys[f"operations.{key}.description"] = where
            for parameter in operation.get("parameters", []):
                keys[f"operations.{key}.params.{parameter['name']}"] = where
                if not parameter.get("description"):
                    undocumented[f"{key}.{parameter['name']}"] = where
            for content in operation.get("requestBody", {}).get("content", {}).values():
                if "$ref" not in content["schema"]:  # a file as the whole body: no fields
                    continue
                name = content["schema"]["$ref"].rsplit("/", 1)[-1]
                for field, schema in spec["components"]["schemas"][name]["properties"].items():
                    fields[f"fields.{name}.{field}"] = where
                    if not schema.get("description"):
                        undocumented[f"{name}.{field}"] = where
    return keys, fields, undocumented


def translated(service: str) -> set[str]:
    texts = json.loads(SPANISH.read_text(encoding="utf-8"))[service]
    found = {f"tags.{tag}" for tag, text in texts["tags"].items() if text}
    found |= {f"fields.{name}" for name, text in texts["fields"].items() if text}
    for key, operation in texts["operations"].items():
        found |= {f"operations.{key}.{part}" for part in ("summary", "description") if operation.get(part)}
        found |= {f"operations.{key}.params.{name}" for name, text in operation.get("params", {}).items() if text}
    return found


@pytest.mark.parametrize("service", SERVICES)
def test_everything_is_described_in_english(service: str) -> None:
    assert described(service)[2] == {}


@pytest.mark.parametrize("service", SERVICES)
def test_spanish_matches_the_api(service: str) -> None:
    keys, fields, _ = described(service)
    expected = set(keys) | set(fields)
    found = translated(service)
    assert sorted(expected - found) == [], f"missing in {SPANISH.name}"
    assert sorted(found - expected) == [], f"stale in {SPANISH.name}"
