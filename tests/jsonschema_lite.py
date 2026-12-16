"""A checker for the part of JSON Schema that docs/blueprint.schema.json uses: type, required,
properties, additionalProperties false, items and a local $ref. No library is needed."""

from __future__ import annotations


_TYPES = {"string": str, "object": dict, "array": list, "null": type(None), "boolean": bool}


def problems(value, schema: dict, root: dict | None = None, path: str = "$") -> list[str]:
    """What is wrong with the value, as one line each. An empty list means it fits the schema."""
    root = root or schema
    if "$ref" in schema:
        schema = _resolve(schema["$ref"], root)
    wanted = schema.get("type")
    if wanted:
        kinds = wanted if isinstance(wanted, list) else [wanted]
        if not any(isinstance(value, _TYPES[kind]) for kind in kinds):
            return [f"{path}: is not {' or '.join(kinds)}"]
    found: list[str] = []
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        found += [f"{path}: missing {key}" for key in schema.get("required", []) if key not in value]
        if schema.get("additionalProperties") is False:
            found += [f"{path}: unknown {key}" for key in value if key not in properties]
        for key, item in value.items():
            if key in properties:
                found += problems(item, properties[key], root, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for number, item in enumerate(value):
            found += problems(item, schema["items"], root, f"{path}[{number}]")
    return found


def _resolve(reference: str, root: dict) -> dict:
    """What a local reference such as #/$defs/component points to."""
    target = root
    for part in reference.removeprefix("#").split("/"):
        if part:
            target = target[part]
    return target
