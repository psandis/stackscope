"""Merge components that describe the same thing within one project."""

from __future__ import annotations

import posixpath
import re

from ..config import CONFIG
from ..model import Blueprint, Component, Relationship
from ..model.vocabulary import COMPONENT, LINK, TAG


def reconcile_components(blueprint: Blueprint) -> None:
    project_stem = _normalized_stem(blueprint.name)
    generic_names = CONFIG["generic_application_names"]
    mergeable = [
        component
        for component in blueprint.components.values()
        if component.type in {COMPONENT.application, COMPONENT.service}
    ]

    by_stem: dict[tuple[str, str], list[Component]] = {}
    for component in mergeable:
        by_stem.setdefault((component.metadata.get("namespace", ""), _normalized_stem(component.name)), []).append(component)

    for group in by_stem.values():
        # Two packages, each with a package file of its own in its own folder, are two things.
        packages = {posixpath.dirname(item.source_path or "") for item in group
                    if set(item.tags) & {TAG.package_manifest, TAG.build_file}}
        if len(group) < 2 or len(packages) > 1:
            continue
        canonical_id = _select_canonical_component(group, project_stem)
        for component in list(group):
            if component.id != canonical_id and component.id in blueprint.components and canonical_id in blueprint.components:
                blueprint.merge_components(component.id, canonical_id)

    project_candidate = _find_project_component(blueprint, project_stem)
    if project_candidate is None:
        return

    generic_ids = [
        component.id
        for component in list(blueprint.components.values())
        if component.type in {COMPONENT.application, COMPONENT.service}
        and not component.metadata.get("namespace")
        and component.id != project_candidate.id
        and _normalized_stem(component.name) in generic_names
    ]
    if len(generic_ids) == 1:
        blueprint.merge_components(generic_ids[0], project_candidate.id)

    upstream_ids = [
        component.id
        for component in list(blueprint.components.values())
        if component.type == COMPONENT.service
        and not component.metadata.get("namespace")
        and _normalized_stem(component.name) in generic_names
        and "upstream" in component.name.lower()
    ]
    for upstream_id in upstream_ids:
        if upstream_id in blueprint.components and project_candidate.id in blueprint.components:
            blueprint.merge_components(upstream_id, project_candidate.id)

    _link_kubernetes_services(blueprint)


def _find_project_component(blueprint: Blueprint, project_stem: str) -> Component | None:
    candidates = [
        component
        for component in blueprint.components.values()
        if component.type in {COMPONENT.application, COMPONENT.service}
        and not component.metadata.get("namespace") and _normalized_stem(component.name) == project_stem
    ]
    if not candidates:
        return None
    canonical_id = _select_canonical_component(candidates, project_stem)
    return blueprint.components.get(canonical_id)


def _select_canonical_component(components: list[Component], project_stem: str) -> str:
    ordered = sorted(
        components,
        key=lambda item: (
            _normalized_stem(item.name) != project_stem,
            item.type != COMPONENT.application,
            -len(item.name),
            item.id,
        ),
    )
    return ordered[0].id


def _normalized_stem(value: str) -> str:
    lowered = value.lower()
    for suffix in CONFIG["service_name_suffixes"]:
        if lowered.endswith(suffix):
            lowered = lowered[: -len(suffix)]
    return re.sub(r"[^a-z0-9]+", "", lowered)


def _link_kubernetes_services(blueprint: Blueprint) -> None:
    app_components = [
        component for component in blueprint.components.values() if component.type in {COMPONENT.application, COMPONENT.service}
    ]
    for component in list(blueprint.components.values()):
        if component.technology != "kubernetes-service":
            continue

        namespace = component.metadata.get("namespace")
        target = _resolve_kubernetes_service_target(
            component, [app for app in app_components if app.metadata.get("namespace") == namespace],
        )
        if target is None:
            continue

        blueprint.add_relationship(
            Relationship(
                source=component.id,
                target=target.id,
                type=LINK.exposes,
                label=LINK.exposes,
                metadata={"source_path": component.source_path or ""},
            )
        )


def _resolve_kubernetes_service_target(service_component: Component, app_components: list[Component]) -> Component | None:
    selectors = service_component.metadata.get("selectors", {})
    if isinstance(selectors, dict):
        selector_values = {_normalized_stem(str(value)) for value in selectors.values()}
        for app_component in app_components:
            app_stem = _normalized_stem(app_component.name)
            if app_stem in selector_values:
                return app_component
            aliases = app_component.metadata.get("aliases", [])
            if isinstance(aliases, list) and any(_normalized_stem(str(alias)) in selector_values for alias in aliases):
                return app_component

    service_stem = _normalized_stem(service_component.name)
    for app_component in app_components:
        candidate_stems = {_normalized_stem(app_component.name)}
        aliases = app_component.metadata.get("aliases", [])
        if isinstance(aliases, list):
            candidate_stems.update(_normalized_stem(str(alias)) for alias in aliases)
        if service_stem in candidate_stems:
            return app_component
    return None
