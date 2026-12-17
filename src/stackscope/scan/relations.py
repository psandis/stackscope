"""Which part names which other part, in any language. The rules are in config/relations.json.

A line is drawn from A to B when a file, or a block of a file, that belongs to A holds an address
that names B. When a name fits more than one part, or the owner is unknown, nothing is drawn.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from ..config import CONFIG
from ..config.loader import _load
from ..model import Blueprint, Component, Relationship
from ..utils import project_file, slugify
from .deployment import Setting, addressed, bare_address, framework_settings, read_deployment, setting_reads, workload_part
from .file_types import is_left_out, is_secret, kind_of, suffix_of, without_comments
from .inventory import RULES as INVENTORY
from .languages import languages
from ..model.vocabulary import COMPONENT, CONFIDENCE, FILE, META, TAG


RULES = _load("relations.json")
_WORD = re.compile(RULES["word"])
_IDENTIFIER = re.compile(RULES["identifier"])
_STARTUP = _load("graph.json")["startup_order"]
_ADDRESSES = [re.compile(pattern) for pattern in RULES["address_patterns"]]
_URLS = set(RULES["address_in_code"]["in_a_sentence"])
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
        sources = [item for item in files if kind_of(item) == FILE.code and (not folder or item.startswith(f"{folder}/"))]
        if sources and not any(item.type in (COMPONENT.application, COMPONENT.service) and slugify(item.name) == slugify(title)
                               for item in blueprint.components.values()):
            blueprint.add_component(Component(id=slugify(title), name=title, type=COMPONENT.application,
                                              source_path=name, tags=[TAG.build_file], metadata={"sources": [f"{name}:1"]}))


def join_built(blueprint: Blueprint, root: Path, files: list[str]) -> None:
    """A folder that is built into the image a service runs is that service's code.

    The package in that folder is the same thing as the service, whatever it is called. Nothing is
    joined when one image has two folders, or one folder ends up in two services.
    """
    declared: dict[str, set[str]] = {}
    texts: dict[str, str] = {}
    for name in files:
        if kind_of(name) != FILE.config:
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
        if part.type != COMPONENT.application and part.metadata.get("build"):
            services.setdefault(str(part.metadata["build"]), []).append(key)
    for key, part in parts.items():
        owners = services.get(posixpath.dirname(part.source_path or ""), [])
        if part.type == COMPONENT.application and len(owners) == 1:
            blueprint.merge_components(key, owners[0])


def _image(value: str) -> str:
    """The repository name without registry, tag or digest."""
    return value.split("@")[0].rsplit("/", 1)[-1].split(":")[0].lower()


def is_startup_order(relationship) -> bool:
    """Only said to start first: no address and no call shows that anything passes between them."""
    return (relationship.type == _STARTUP["type"] and relationship.label == _STARTUP["label"]
            and not set(_STARTUP["shown_by"]) & set(relationship.metadata))


def link_parts(blueprint: Blueprint, root: Path, files: list[str]) -> None:
    deployment = read_deployment(root, files, RULES["deployment"])
    files = [name for name in files if name not in deployment.excluded]
    join_built(blueprint, root, files)
    parts = {key: item for key, item in blueprint.components.items() if item.type in RULES["part_types"]}
    names = _names(parts)
    folders = _folders(parts, files)
    linked = {(r.source, r.target) for r in blueprint.relationships
              if r.type not in RULES["ignored_link_types"] and not is_startup_order(r)}
    # An address between two that were only said to start in order shows that the order is a connection.
    started = {(r.source, r.target): r for r in blueprint.relationships if is_startup_order(r)}
    _link_settings(blueprint, root, files, deployment, names, folders, linked, started)
    _link_manifest_addresses(blueprint, names, linked, started)
    environment: dict[str, dict[str, str]] = {}
    copied = _copied_configs(root, files)
    for name in [*files, *sorted(copied - set(files))]:
        kind = FILE.config if name in copied else kind_of(name)
        if kind not in (FILE.code, FILE.config) or _for_someone_else(name, folders):
            continue
        try:
            if name in copied and (root / name).stat().st_size > INVENTORY["max_text_bytes"]:
                continue
            text = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for owner, block, first_line in _blocks(name, text, names, folders):
            if owner not in blueprint.components:
                continue
            namespace = blueprint.components[owner].metadata.get("namespace")
            if kind == FILE.config:
                for pattern in _ENVIRONMENT:
                    for match in pattern.finditer(block):
                        environment.setdefault(owner, {}).setdefault(match.group("name"), match.group("value"))
            # What a deployment file says is read from its structure above, not from its lines.
            in_code = languages().address_calls.get(suffix_of(name), []) if kind == FILE.code else []
            for pattern in [] if name in deployment.files else [*_ADDRESSES, *in_code]:
                for match in pattern.finditer(block):
                    target = workload_part(match.group("host"), names, namespace)
                    if not target or target == owner:
                        continue
                    if kind == FILE.code and pattern.pattern in _URLS and _in_a_sentence(block, match.start()):
                        continue
                    where = first_line + block.count("\n", 0, match.start())
                    if (owner, target) in started:
                        # The pair was only said to start in order; this line shows what passes between them.
                        earlier = started.pop((owner, target))
                        earlier.metadata.update({META.address: True, META.source_path: name, META.line: where})
                        linked.add((owner, target))
                        continue
                    if (owner, target) in linked:
                        continue
                    linked.add((owner, target))
                    metadata = {
                        "source_path": name,
                        "line": where,
                        # An address in configuration is set up; one in code is only written there.
                        "confidence": CONFIDENCE.found if kind == FILE.config else CONFIDENCE.inferred,
                    }
                    if match.groupdict().get("port"):
                        metadata["port"] = int(match.group("port"))
                    blueprint.add_relationship(Relationship(source=owner, target=target, type=RULES["link"]["type"],
                                                            label=RULES["link"]["label"], metadata=metadata))
    _confirm_by_calls(blueprint, root, files, names, folders, environment)


def _in_a_sentence(text: str, start: int) -> bool:
    """Whether words come before the address inside the same quoted text: it is then told about, not used."""
    opened, before = "", ""
    position = text.rfind("\n", 0, start) + 1
    while position < start:
        character = text[position]
        if opened and character == "\\":
            position += 2
            continue
        if opened:
            opened, before = ("", "") if character == opened else (opened, before + character)
        elif character in RULES["address_in_code"]["quotes"]:
            opened = character
        position += 1
    return bool(opened) and any(character.isspace() for character in before)


def _link_settings(blueprint: Blueprint, root: Path, files: list[str], deployment, names: dict, folders: dict,
                   linked: set, started: dict) -> None:
    """Links from the addresses the deployment files give to each workload; the rule is in deployment.py."""
    _mounted(blueprint, root, deployment, names)
    reads: dict[tuple[str, str], tuple[str, int]] = {}
    for name, setting, line in setting_reads(root, files):
        for owner, _, _ in _blocks(name, "", names, folders):
            reads.setdefault((owner, setting), (name, line))
    known = framework_settings()
    given = [(workload_part(workload, names, namespace), namespace, settings)
             for (namespace, workload), settings in deployment.workloads.items()]
    local = _settings_files(root, names, folders) + _own_settings(root, files, names, folders)
    given.extend((owner, blueprint.components[owner].metadata.get("namespace"), settings)
                 for owner, settings in local if owner in blueprint.components)
    for owner, namespace, settings in given:
        if not owner or owner not in blueprint.components:
            continue
        frameworks = blueprint.components[owner].metadata.get("frameworks", [])
        by_itself = set().union(*(known.get(item.split()[0], set()) for item in frameworks), set())
        for variable, setting in settings:
            hosts = addressed(setting.value, _ADDRESSES) or [
                (bare_address(variable, setting.value, RULES["deployment"]["bare_name_endings"]), None)]
            seen = set()
            for host, port in hosts:
                target = workload_part(host, names, namespace) if host else ""
                if target and target != owner and target not in seen:
                    seen.add(target)
                    _link_setting(blueprint, owner, target, port, variable, setting, reads, by_itself, linked, started)


def _link_setting(blueprint: Blueprint, owner: str, target: str, port: int | None, variable: str, setting: Setting,
                  reads: dict, by_itself: set, linked: set, started: dict) -> None:
    read = reads.get((owner, variable))
    if not read and setting.shared and variable not in by_itself:
        return
    path, line = (setting.file, setting.line) if setting.example else read or (setting.file, setting.line)
    metadata = {META.source_path: path, META.line: line, "confidence": CONFIDENCE.found, META.address: True}
    if port:
        metadata["port"] = port
    # A pair that was only said to start in order, or that an address already joined, is now shown
    # from the line that holds the address or reads it.
    earlier = started.get((owner, target)) or next(
        (item for item in blueprint.relationships
         if (item.source, item.target) == (owner, target) and item.metadata.get(META.address)), None)
    if earlier is not None:
        earlier.metadata.update(metadata)
        linked.add((owner, target))
    elif (owner, target) not in linked:
        linked.add((owner, target))
        blueprint.add_relationship(Relationship(source=owner, target=target, type=RULES["link"]["type"],
                                                label=RULES["link"]["label"], metadata=metadata))


def _link_manifest_addresses(blueprint: Blueprint, names: dict, linked: set, started: dict) -> None:
    """An address a part's own package file names, such as the development proxy of a web application."""
    for owner, part in list(blueprint.components.items()):
        for address in part.metadata.get("connections", []):
            target = workload_part(address["host"], names)
            if not target or target == owner or not address["source"].endswith(tuple(RULES["build_files"])):
                continue
            metadata = {META.source_path: address["source"], META.line: address["line"], "confidence": CONFIDENCE.found, META.address: True}
            earlier = started.get((owner, target))
            if earlier is not None:
                earlier.metadata.update(metadata)
                linked.add((owner, target))
            elif (owner, target) not in linked:
                linked.add((owner, target))
                blueprint.add_relationship(Relationship(source=owner, target=target, type=RULES["link"]["type"],
                                                        label=RULES["link"]["label"], metadata=metadata))


def _mounted(blueprint: Blueprint, root: Path, deployment, names: dict) -> None:
    """A gateway configuration that a service mounts is that service; addresses in mounted and copied
    configuration files belong to the service."""
    for path, service in sorted(deployment.mounts.items()):
        # A gateway is often called what its service is called; the service is the one the deployment declares.
        declared = {key for key in names.get(slugify(service), set())
                    if key in blueprint.components and set(blueprint.components[key].tags) & set(RULES["declaring_tags"])}
        owner = _single(declared) or ""
        if not owner or owner not in blueprint.components:
            continue
        for gateway in [item for item in blueprint.components.values()
                        if item.type == COMPONENT.gateway and item.id != owner
                        and (item.source_path == path or (item.source_path or "").startswith(f"{path}/"))]:
            technology = gateway.technology
            blueprint.merge_components(gateway.id, owner)
            # What the gateway was known by, its server names too, now means the service.
            for found in names.values():
                if gateway.id in found:
                    found.discard(gateway.id)
                    found.add(owner)
            blueprint.components[owner].type, blueprint.components[owner].technology = COMPONENT.gateway, technology


def _copied_configs(root: Path, files: list[str]) -> set[str]:
    """Files a Dockerfile copies into the settings of its image, whatever their ending is."""
    rule, found = RULES["copied_config"], set()
    for name in files:
        if posixpath.basename(name) not in rule["files"]:
            continue
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in re.finditer(rule["pattern"], text, flags=re.MULTILINE):
            path = posixpath.normpath(posixpath.join(posixpath.dirname(name), match.group("source")))
            if not is_secret(path) and project_file(root, path):
                found.add(path)
    return found


def _for_someone_else(name: str, folders: dict) -> bool:
    """A settings file of a framework that is not in the standard place, such as one a configuration server
    hands out: it says nothing about the part whose folder it is in."""
    rule, parent = RULES["own_settings"], posixpath.dirname(name)
    return (bool(re.match(rule["name"], posixpath.basename(name)))
            and parent not in folders and not re.search(rule["places"], parent))


def _own_settings(root: Path, files: list[str], names: dict, folders: dict) -> list:
    """(owner, [(name, Setting)]) for the addresses in a framework's settings file in a part's own folder. It is
    written for that part, so it needs no reading line."""
    rule, found = RULES["own_settings"], []
    for name in files:
        if not re.match(rule["name"], posixpath.basename(name)) or is_left_out(name):
            continue
        if _for_someone_else(name, folders):
            continue
        try:
            if (root / name).stat().st_size > rule["max_bytes"]:
                continue
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        settings = []
        for match in re.finditer(rule["pattern"], text):
            key, value = match.group("name"), match.group("value").strip("\"'")
            if not (any(mark in value for mark in rule["address_marks"]) or key.endswith(tuple(rule["name_endings"]))):
                continue
            variable = "_HOST" if key.endswith(tuple(rule["name_endings"])) else key
            settings.append((variable, Setting(value, name, text.count("\n", 0, match.start("value")) + 1, False)))
        found += [(owner, settings) for owner, _, _ in _blocks(name, "", names, folders) if settings]
    return found


def _settings_files(root: Path, names: dict, folders: dict) -> list:
    """(owner, [(name, Setting)]) for settings written as JSON keys in a part's folder. They count like shared
    settings: only when the part's code reads the name."""
    rule, found = RULES["settings_files"], []
    for folder in sorted(folders):
        for path in sorted((root / folder).rglob("*")):
            name = path.relative_to(root).as_posix()
            if (not name.endswith(tuple(rule["suffixes"])) or path.name in rule["not"] or is_secret(name) or not project_file(root, name)
                    or set(path.relative_to(root).parts) & set(CONFIG["ignored_directories"]) or path.stat().st_size > rule["max_bytes"]):
                continue
            found += _setting_keys(root, name, names, folders)
    return found


def _setting_keys(root: Path, name: str, names: dict, folders: dict) -> list:
    rule = RULES["settings_files"]
    try:
        text = (root / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    settings = [(match.group("name"), Setting(match.group("value"), name, text.count("\n", 0, match.start()) + 1, True))
                for match in re.finditer(rule["pattern"], text)]
    return [(owner, settings) for owner, _, _ in _blocks(name, "", names, folders) if settings]


def _confirm_by_calls(blueprint: Blueprint, root: Path, files: list[str], names: dict, folders: dict, environment: dict) -> None:
    """A call that is given a configured address shows that the code uses it, not only that it is set."""
    for name in files:
        if kind_of(name) != FILE.code:
            continue
        try:
            text = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for owner, block, first_line in _blocks(name, text, names, folders):
            bound = _bound_names(block)
            for match in _CALL.finditer(block):
                for word in _WORD.findall(match.group("arguments")):
                    value = environment.get(owner, {}).get(bound.get(word, word))
                    if value is None:
                        continue
                    target = next((found for pattern in _ADDRESSES if (hit := pattern.search(value))
                                   and (found := workload_part(hit.group("host"), names))), None)
                    target = target or _single(names.get(slugify(value), set()))
                    if not target or target == owner:
                        continue
                    line = first_line + block.count("\n", 0, match.start())
                    evidence = f"{name}:{line} {match.group('call')}"
                    existing = [r for r in blueprint.relationships if (r.source, r.target) == (owner, target)
                                and r.type not in RULES["ignored_link_types"]]
                    for relationship in existing:
                        relationship.metadata.setdefault(META.call, evidence)
                        relationship.metadata["confidence"] = CONFIDENCE.found
                    if not existing:
                        blueprint.add_relationship(Relationship(
                            source=owner, target=target, type=RULES["link"]["type"], label=RULES["link"]["label"],
                            metadata={"source_path": name, "line": line, "confidence": CONFIDENCE.found, META.call: evidence}))


def _bound_names(text: str) -> dict[str, str]:
    """Words that stand on the same line as a quoted variable name are taken to hold its value."""
    bound: dict[str, str] = {}
    for line in text.splitlines():
        for match in _VARIABLE.finditer(line):
            for word in _IDENTIFIER.findall(line[: match.start()] + line[match.end():]):
                bound.setdefault(word, match.group("name"))
    return bound


def _single(found: set[str]) -> str | None:
    return next(iter(found)) if len(found) == 1 else None


def _names(parts: dict[str, Component]) -> dict[str, set[str]]:
    """Every name a part is known by -> the parts that have it."""
    names: dict[str, set[str]] = {}
    for key, part in parts.items():
        aliases = part.metadata.get("aliases", [])
        qualified = ()
        if TAG.kubernetes in part.tags:
            namespace = part.metadata.get("namespace", "default")
            qualified = (f"{part.name}.{namespace}.svc",)
        for name in (part.name, key, *qualified, *(aliases if isinstance(aliases, list) else [])):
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
            if folder in built and (part.type in (COMPONENT.application, COMPONENT.service) or part.metadata.get("build")):
                owners.setdefault(folder, set()).add(key)
    return {folder: next(iter(found)) for folder, found in owners.items() if len(found) == 1}


def _has_own_code(part: Component) -> bool:
    if part.type not in (COMPONENT.application, COMPONENT.service, COMPONENT.gateway):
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


def _parents(name: str) -> list[str]:
    parts = name.split("/")[:-1]
    return ["/".join(parts[: end + 1]) for end in range(len(parts))]
