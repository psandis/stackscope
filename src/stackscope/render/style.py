"""How components look: provider, name and icon. The catalogue is config/clouds.json."""

from __future__ import annotations

from ..config import CLOUDS, DIAGRAM, ICONS
from ..icons import data_uri, find_icon


def is_message_broker(component) -> bool:
    config = DIAGRAM["system_view"]["bus"]
    return (
        component.metadata.get("extension_type") in config["extension_types"]
        or component.technology in config["technologies"]
    )


def component_provider(component) -> str:
    technology = (component.technology or "").lower()
    name = component.name.lower()
    for provider in CLOUDS["providers"]:
        if technology.startswith(tuple(provider["technology_prefixes"])) or name.startswith(tuple(provider["name_prefixes"])):
            return provider["id"]
    return ""


def component_display_name(component) -> str:
    provider = _provider(component_provider(component))
    if provider is None:
        return component.name
    if component.type == "cloud":
        return provider["cloud_name"]
    rule = _first(provider["names"], (component.technology or "").lower())
    return rule["name"] if rule else component.name


def icon_data_uri(component) -> str | None:
    path = find_icon(component.technology or "", _icon_asset_key(component))
    if path is None:
        for framework in component.metadata.get("frameworks", []):
            key = ICONS["frameworks"].get(framework)
            path = find_icon(key) if key else None
            if path:
                break
    return data_uri(path) if path else None


def _icon_asset_key(component) -> str | None:
    provider = _provider(component_provider(component))
    if provider is None:
        return None
    if component.type == "cloud" and provider.get("cloud_icon"):
        return provider["cloud_icon"]
    rule = _first(provider["icons"], (component.technology or "").lower())
    return rule["icon"] if rule else None


def _provider(identifier: str) -> dict | None:
    return next((item for item in CLOUDS["providers"] if item["id"] == identifier), None)


def _first(rules: list[dict], technology: str) -> dict | None:
    """The first rule whose prefix starts the technology, or whose text is in it."""
    for rule in rules:
        if rule.get("prefix") and technology.startswith(tuple(rule["prefix"])):
            return rule
        if any(part in technology for part in rule.get("contains", [])):
            return rule
    return None
