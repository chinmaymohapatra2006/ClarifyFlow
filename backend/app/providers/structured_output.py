"""Reusable structured JSON output parsing, Pydantic validation, and schema adapters."""

import json
import re
from copy import deepcopy
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.providers.errors import (
    EmptyProviderResponse,
    StructuredOutputValidationFailure,
    UnsupportedModelCapability,
)

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


def parse_and_validate_json(
    raw_text: str | None,
    response_model: type[T],
    *,
    provider: str | None = None,
) -> T:
    """Parse raw model text as JSON and validate against a Pydantic response_model."""
    if raw_text is None or not raw_text.strip():
        raise EmptyProviderResponse(
            "Provider returned an empty response.",
            provider=provider,
        )

    cleaned = raw_text.strip()
    fence_match = _CODE_FENCE_RE.match(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed_json = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise StructuredOutputValidationFailure(
            f"Provider output is not valid JSON: {exc.msg}.",
            provider=provider,
        ) from exc

    try:
        return response_model.model_validate(parsed_json)
    except ValidationError as exc:
        raise StructuredOutputValidationFailure(
            f"Provider JSON failed schema validation ({exc.error_count()} error(s)).",
            provider=provider,
        ) from exc


def _resolve_refs(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, list):
        return [_resolve_refs(item, defs) for item in node]
    if not isinstance(node, dict):
        return node

    if "$ref" in node:
        ref_path = node["$ref"]
        if isinstance(ref_path, str) and ref_path.startswith("#/$defs/"):
            def_name = ref_path.removeprefix("#/$defs/")
            if def_name in defs:
                resolved = deepcopy(defs[def_name])
                extra_keys = {k: v for k, v in node.items() if k != "$ref"}
                resolved.update(extra_keys)
                return _resolve_refs(resolved, defs)

    return {k: _resolve_refs(v, defs) for k, v in node.items() if k != "$defs"}


def to_gemini_response_schema(response_model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic JSON Schema into Gemini REST OpenAPI-subset responseSchema."""
    raw = response_model.model_json_schema()
    defs = raw.get("$defs", {})
    inlined = _resolve_refs(raw, defs)

    def convert(node: Any) -> Any:
        if isinstance(node, list):
            return [convert(item) for item in node]
        if not isinstance(node, dict):
            return node

        # Handle nullable anyOf: [{"type": "string"}, {"type": "null"}]
        if "anyOf" in node:
            variants = [v for v in node["anyOf"] if v != {"type": "null"}]
            is_nullable = len(variants) < len(node["anyOf"])
            if len(variants) == 1:
                converted = convert(variants[0])
                if isinstance(converted, dict):
                    if is_nullable:
                        converted["nullable"] = True
                    if "description" in node and "description" not in converted:
                        converted["description"] = node["description"]
                return converted
            raise UnsupportedModelCapability(
                "Complex multi-type Union schemas are not supported by Gemini responseSchema."
            )

        out: dict[str, Any] = {}
        type_map = {
            "object": "OBJECT",
            "string": "STRING",
            "integer": "INTEGER",
            "number": "NUMBER",
            "boolean": "BOOLEAN",
            "array": "ARRAY",
        }
        if "type" in node and isinstance(node["type"], str):
            mapped = type_map.get(node["type"].lower())
            if not mapped:
                raise UnsupportedModelCapability(
                    f"Unsupported schema type '{node['type']}' for Gemini responseSchema."
                )
            out["type"] = mapped

        for key in ("description", "enum", "required"):
            if key in node:
                out[key] = node[key]

        if "properties" in node and isinstance(node["properties"], dict):
            out["properties"] = {k: convert(v) for k, v in node["properties"].items()}
        if "items" in node:
            out["items"] = convert(node["items"])

        return out

    return convert(inlined)


def to_groq_strict_json_schema(response_model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic JSON Schema to Groq strict json_schema or raise capability error."""
    raw = response_model.model_json_schema()
    defs = raw.get("$defs", {})
    inlined = _resolve_refs(raw, defs)

    def normalize_strict(node: Any) -> Any:
        if isinstance(node, list):
            return [normalize_strict(item) for item in node]
        if not isinstance(node, dict):
            return node

        cleaned = {
            k: v
            for k, v in node.items()
            if k not in {"$schema", "title", "default"}
        }

        if cleaned.get("type") == "object":
            props = cleaned.get("properties")
            if not isinstance(props, dict):
                raise UnsupportedModelCapability(
                    "Free-form object/dict schemas are incompatible with Groq strict json_schema."
                )
            existing_required = set(cleaned.get("required", []))
            if existing_required != set(props.keys()):
                raise UnsupportedModelCapability(
                    "Groq strict json_schema requires all object properties to be required "
                    "(use nullable fields instead of omitted optional keys)."
                )
            cleaned["additionalProperties"] = False
            cleaned["properties"] = {k: normalize_strict(v) for k, v in props.items()}
            cleaned["required"] = list(props.keys())

        if "items" in cleaned:
            cleaned["items"] = normalize_strict(cleaned["items"])
        if "anyOf" in cleaned:
            cleaned["anyOf"] = [normalize_strict(v) for v in cleaned["anyOf"]]

        return cleaned

    return normalize_strict(inlined)
