"""Which part names which other part, in any language. The rules are in config/relations.json.

A line is drawn from A to B when a file, or a block of a file, that belongs to A holds an address
that names B. When a name fits more than one part, or the owner is unknown, nothing is drawn.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from ..config.loader import _load
from ..model import Blueprint, Component, Relationship
from ..utils import slugify
from .file_types import kind_of, without_comments


RULES = _load("relations.json")
_STARTUP = _load("graph.json")["startup_order"]
_ADDRESSES = [re.compile(pattern) for pattern in RULES["address_patterns"]]
_ENVIRONMENT = [re.compile(pattern, re.MULTILINE) for pattern in RULES["environment_patterns"]]
_VARIABLE = re.compile(RULES["variable_name"])
_CALL = re.compile(RULES["call_pattern"])


def add_applications(blueprint: Blueprint, files: list[str]) -> None:
    """A build file of a language without its own reader still makes an application."""
    for name in files:
        if posixpath.basename(name) not in RULES["application_from_build_files"]:
            continue
        folder = posixpath.dirname(name)
        title = posixpath.basename(folder) or blueprint.name
        sources = [item for item in files if kind_of(item) == "code" and (not folder or item.startswith(f"{folder}/"))]
        if sources and not any(item.type in ("application", "service") and slugify(item.name) == slugify(title)
                               for item in blueprint.components.values()):
            blueprint.add_component(Component(id=slugify(title), name=title, type="application",
                                              source_path=name, tags=["build-file"], metadata={"sources": [f"{name}:1"]}))


def join_built(blueprint: Blueprint, root: Path, files: list[str]) -> None:
    """A folder that is built into the image a service runs is that service's code.

    The package in that folder is the same thing as the service, whatever it is called. Nothing is
    joined when one image has two folders, or one folder ends up in two services.
    """
    declared: dict[str, set[str]] = {}
    texts: dict[str, str] = {}
    for name in files:
        if kind_of(name) != "config":
            continue
        try:
            texts[name] = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for rule in RULES["build_declarations"]:
            if name.endswith(tuple(rule["suffixes"])):
                for match in re.finditer(rule["pattern"], texts[name]):
                    folder = posixpath.normpath(posixpath.join(posixpath.dirname(name), match.group("folder")))
                    declared.setdefault(_image(match.group("image")), set()).add(folder)

    parts = {key: item for key, item in blueprint.components.items() if item.type in RULES["part_types"]}
    names = _names(parts)
    built: dict[str, set[str]] = {}
    for name, text in texts.items():
        for owner, block, _ in _blocks(name, text, names, {}):
            for match in re.finditer(RULES["run_image"], block, flags=re.MULTILINE):
                folder = _single(declared.get(_image(match.group("image")), set()))
                if folder and folder != ".":
                    built.setdefault(owner, set()).add(folder)
    for key, folders in built.items():
        if len(folders) == 1:
            parts[key].metadata.setdefault("build", next(iter(folders)))

    services: dict[str, list[str]] = {}
    for key, part in parts.items():
        if part.type != "application" and part.metadata.get("build"):
            services.setdefault(str(part.metadata["build"]), []).append(key)
    for key, part in parts.items():
        owners = services.get(posixpath.dirname(part.source_path or ""), [])
        if part.type == "application" and len(owners) == 1:
            blueprint.merge_components(key, owners[0])


def _image(value: str) -> str:
    """The repository name without registry, tag or digest."""
    return value.split("@")[0].rsplit("/", 1)[-1].split(":")[0].lower()


def is_startup_order(relationship) -> bool:
    """Only said to start first: no address and no call shows that anything passes between them."""
    return (relationship.type == _STARTUP["type"] and relationship.label == _STARTUP["label"]
            and not set(_STARTUP["shown_by"]) & set(relationship.metadata))


def link_parts(blueprint: Blueprint, root: Path, files: list[str]) -> None:
    join_built(blueprint, root, files)
    parts = {key: item for key, item in blueprint.components.items() if item.type in RULES["part_types"]}
    names = _names(parts)
    folders = _folders(parts, files)
    linked = {(r.source, r.target) for r in blueprint.relationships
              if r.type not in RULES["ignored_link_types"] and not is_startup_order(r)}
    # An address between two that were only said to start in order shows that the order is a connection.
    started = {(r.source, r.target): r for r in blueprint.relationships if is_startup_order(r)}
    environment: dict[str, dict[str, str]] = {}
    for name in files:
        kind = kind_of(name)
        if kind not in ("code", "config"):
            continue
        try:
            text = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for owner, block, first_line in _blocks(name, text, names, folders):
            if kind == "config":
                for pattern in _ENVIRONMENT:
                    for match in pattern.finditer(block):
                        environment.setdefault(owner, {}).setdefault(match.group("name"), match.group("value"))
            for pattern in _ADDRESSES:
                for match in pattern.finditer(block):
                    target = _target(match, names, blueprint)
                    if target is None or target == owner or (owner, target) in linked:
                        continue
                    linked.add((owner, target))
                    if (owner, target) in started:
                        started[(owner, target)].metadata["address"] = True
                        continue
                    metadata = {
                        "source_path": name,
                        "line": first_line + block.count("\n", 0, match.start()),
                        # An address in configuration is set up; one in code is only written there.
                        "confidence": "found" if kind == "config" else "inferred",
                    }
                    if match.group("port"):
                        metadata["port"] = int(match.group("port"))
                    blueprint.add_relationship(Relationship(source=owner, target=target, type=RULES["link"]["type"],
                                                            label=RULES["link"]["label"], metadata=metadata))
    _confirm_by_calls(blueprint, root, files, names, folders, environment)


def _confirm_by_calls(blueprint: Blueprint, root: Path, files: list[str], names: dict, folders: dict, environment: dict) -> None:
    """A call that is given a configured address shows that the code uses it, not only that it is set."""
    for name in files:
        if kind_of(name) != "code":
            continue
        try:
            text = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for owner, block, first_line in _blocks(name, text, names, folders):
            bound = _bound_names(block)
            for match in _CALL.finditer(block):
                for word in re.findall(r"\w+", match.group("arguments")):
                    value = environment.get(owner, {}).get(bound.get(word, word))
                    if value is None:
                        continue
                    target = next((found for pattern in _ADDRESSES if (hit := pattern.search(value))
                                   and (found := _target(hit, names, blueprint))), None)
                    target = target or _single(names.get(slugify(value), set()))
                    if target is None or target == owner:
                        continue
                    line = first_line + block.count("\n", 0, match.start())
                    evidence = f"{name}:{line} {match.group('call')}"
                    existing = [r for r in blueprint.relationships if (r.source, r.target) == (owner, target)
                                and r.type not in RULES["ignored_link_types"]]
                    for relationship in existing:
                        relationship.metadata.setdefault("call", evidence)
                        relationship.metadata["confidence"] = "found"
                    if not existing:
                        blueprint.add_relationship(Relationship(
                            source=owner, target=target, type=RULES["link"]["type"], label=RULES["link"]["label"],
                            metadata={"source_path": name, "line": line, "confidence": "found", "call": evidence}))


def _bound_names(text: str) -> dict[str, str]:
    """Words that stand on the same line as a quoted variable name are taken to hold its value."""
    bound: dict[str, str] = {}
    for line in text.splitlines():
        for match in _VARIABLE.finditer(line):
            for word in re.findall(r"[A-Za-z_]\w+", line[: match.start()] + line[match.end():]):
                bound.setdefault(word, match.group("name"))
    return bound


def _single(found: set[str]) -> str | None:
    return next(iter(found)) if len(found) == 1 else None


def _names(parts: dict[str, Component]) -> dict[str, set[str]]:
    """Every name a part is known by -> the parts that have it."""
    names: dict[str, set[str]] = {}
    for key, part in parts.items():
        aliases = part.metadata.get("aliases", [])
        for name in (part.name, key, *(aliases if isinstance(aliases, list) else [])):
            names.setdefault(slugify(str(name)), set()).add(key)
    return names


def _folders(parts: dict[str, Component], files: list[str]) -> dict[str, str]:
    """Folder -> the one part whose code or build file it holds."""
    owners: dict[str, set[str]] = {}
    built = {posixpath.dirname(item) for item in files
             if posixpath.basename(item) in RULES["build_files"] or item.endswith(tuple(RULES["build_file_suffixes"]))}
    names = _names({key: part for key, part in parts.items() if _has_own_code(part)})
    for folder in {parent for item in files for parent in _parents(item)}:
        found = names.get(slugify(posixpath.basename(folder)), set())
        if len(found) == 1:
            owners.setdefault(folder, set()).update(found)
    for key, part in parts.items():
        for folder in (posixpath.dirname(part.source_path or ""), str(part.metadata.get("build") or "")):
            folder = "" if folder == "." else folder
            if folder in built and (part.type in ("application", "service") or part.metadata.get("build")):
                owners.setdefault(folder, set()).add(key)
    return {folder: next(iter(found)) for folder, found in owners.items() if len(found) == 1}


def _has_own_code(part: Component) -> bool:
    if part.type not in ("application", "service", "gateway"):
        return False
    return bool(part.metadata.get("build")) or not part.metadata.get("image")


def _blocks(name: str, text: str, names: dict, folders: dict):
    """(owner, text, first line) for the parts of a file whose owner is known."""
    for rule in RULES["blocks"]:
        if not name.endswith(tuple(rule["suffixes"])):
            continue
        line, found = 1, []
        for block in re.split(rule["separator"], text, flags=re.MULTILINE):
            declared = re.search(rule["owner"], block, flags=re.MULTILINE)
            owners = names.get(slugify(declared.group(1)), set()) if declared else set()
            if len(owners) == 1:
                found.append((next(iter(owners)), block, line))
            line += block.count("\n") + 1
        if found:
            yield from found
            return
    folder = posixpath.dirname(name)
    while True:
        if folder in folders:
            yield folders[folder], text, 1
            return
        if not folder:
            return
        folder = posixpath.dirname(folder)


def _target(match: re.Match, names: dict, blueprint: Blueprint) -> str | None:
    found = names.get(slugify(match.group("host")), set())
    if len(found) == 1:
        return next(iter(found))
    scheme = match.groupdict().get("scheme")
    technology = RULES["scheme_technologies"].get((scheme or "").removeprefix("jdbc:"))
    if not technology:
        return None
    matching = [key for key, item in blueprint.components.items() if item.technology == technology]
    return matching[0] if len(matching) == 1 else None


def _parents(name: str) -> list[str]:
    parts = name.split("/")[:-1]
    return ["/".join(parts[: end + 1]) for end in range(len(parts))]
