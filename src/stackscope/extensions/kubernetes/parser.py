from __future__ import annotations

from stackscope.model import Blueprint, Component
from stackscope.scan.yaml_tree import TEMPLATED, mapping, text as value_of, written_documents
from stackscope.utils import located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    for document in written_documents(text):
        fields = mapping(document)
        kind = value_of(fields["kind"][1]) if "kind" in fields else ""
        metadata = mapping(fields["metadata"][1]) if "metadata" in fields else {}
        resource_name = value_of(metadata["name"][1]) if "name" in metadata else ""
        if not kind or not resource_name or TEMPLATED in resource_name:
            continue
        namespace = value_of(metadata["namespace"][1]) if "namespace" in metadata else ""
        component_id = slugify(resource_name)
        scope = {}
        if namespace and namespace != "default":
            component_id = f"{slugify(namespace)}__{component_id}"
            scope["namespace"] = namespace
        component = blueprint.add_component(
            Component(
                id=component_id,
                name=resource_name,
                type=rules["kinds"].get(kind, rules["default_type"]),
                technology=f"{rules['technology_prefix']}{kind.lower()}",
                source_path=source_path,
                tags=["kubernetes"],
                metadata={
                    **scope,
                    **_selectors(kind, fields, rules),
                    **located(source_path, metadata["name"][0]),
                },
            )
        )
        # What runs says what the thing of this name is; a volume claim or a setting of the same name does not.
        prefix, found = rules["technology_prefix"], str(component.technology)
        if found.startswith(prefix) and _rank(kind, rules) < _rank(found.removeprefix(prefix), rules):
            component.type = rules["kinds"].get(kind, rules["default_type"])
            component.technology = f"{rules['technology_prefix']}{kind.lower()}"
            component.source_path = source_path


def _rank(kind: str, rules: dict) -> int:
    order = [item.lower() for item in rules["kind_precedence"]]
    return order.index(kind.lower()) if kind.lower() in order else len(order)


def _selectors(kind: str, fields: dict, rules: dict) -> dict[str, object]:
    if kind != rules["selector_kind"] or "spec" not in fields:
        return {}
    spec = mapping(fields["spec"][1])
    selectors = {key: value_of(node) for key, (_, node) in mapping(spec["selector"][1]).items()} if "selector" in spec else {}
    return {"selectors": selectors} if selectors else {}
