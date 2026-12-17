"""What the deployment files say: which workload is given which address, and whether it uses it.

Compose and Kubernetes files are read as YAML, not as lines of text. A workload A is linked to B when a
setting of A holds an address whose host is exactly B, and one of these holds: A's code reads the
setting; the setting is written for A itself; or a framework of A reads a setting of that name. A shared
setting that A does not read says nothing about A. Settings are in config/relations.json.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..extensions import extensions, matches_file
from .file_types import suffix_of, without_comments
from .languages import languages
from .yaml_tree import documents, items as _items, mapping as _mapping, text as _text
from ..utils import project_file, slugify


@dataclass
class Setting:
    value: str
    file: str
    line: int
    shared: bool  # it came with a whole map of settings, not written for this workload
    example: bool = False  # from an example settings file that stands in for one that is not in the project


@dataclass
class Deployment:
    workloads: dict = field(default_factory=dict)  # (namespace or None, workload name) -> [(setting name, Setting)]
    files: set = field(default_factory=set)  # the files that were read and understood
    excluded: set = field(default_factory=set)  # Compose documents outside the extension selection
    mounts: dict = field(default_factory=dict)  # file of the project -> the compose service it is mounted into


def read_deployment(root: Path, files: list[str], rules: dict) -> Deployment:
    """Every workload of the Compose and Kubernetes files with the settings it is given."""
    result = Deployment()
    parsed = []
    compose_rule = next((extension.files for extension in extensions() if extension.name == "docker_compose"), {})
    for name in files:
        if not name.endswith(tuple(rules["suffixes"])):
            continue
        try:
            found = [_mapping(node) for node in documents((root / name).read_text(encoding="utf-8"))]
        except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError):
            continue  # a template, or not YAML: the line based reading still looks at it
        parsed.extend((name, document) for document in found)
    maps = _config_maps(parsed, rules)
    for name, document in parsed:
        if "services" in document and "kind" not in document:
            if matches_file(compose_rule, name, root.name):
                result.files.add(name)
                _compose(result, root, name, document, rules)
            else:
                result.excluded.add(name)
        elif "kind" in document and "apiVersion" in document:
            result.files.add(name)
            _kubernetes(result, name, document, maps, rules)
    return result


def _value(mapping: dict, *path: str):
    """The node at a path of keys, or None."""
    node = None
    for key in path:
        if key not in mapping:
            return None
        node = mapping[key][1]
        mapping = _mapping(node)
    return node


def _compose(result: Deployment, root: Path, name: str, document: dict, rules: dict) -> None:
    for service, (_, node) in _mapping(document["services"][1]).items():
        settings = result.workloads.setdefault((None, service), [])
        fields = _mapping(node)
        volumes = fields.get("volumes")
        for item in _items(volumes[1]) if volumes else []:
            entry = _mapping(item)
            source = _text(entry["source"][1]) if "source" in entry else _text(item).partition(":")[0]
            if source.startswith("."):
                result.mounts[posixpath.normpath(posixpath.join(posixpath.dirname(name), source))] = service
        for key in rules["command_keys"]:
            if key in fields:
                _, value = fields[key]
                for item in _items(value) or [value]:
                    settings.append((key, Setting(_text(item), name, item.start_mark.line + 1, False)))
        variables = dict(_example_settings(root, name, fields.get("env_file"), rules))
        environment = fields.get("environment")
        if environment is not None:
            variables.update((key, Setting(_text(value), name, line, False))
                             for key, (line, value) in _mapping(environment[1]).items())
            for item in _items(environment[1]):
                key, _, value = _text(item).partition("=")
                variables[key] = Setting(value, name, item.start_mark.line + 1, False)
        settings.extend(variables.items())


def _example_settings(root: Path, compose: str, entry, rules: dict) -> list:
    """A service asks for a settings file that is not in the project: its example says which names it holds.

    The real file is never opened. Such a setting counts only when the service's code reads it.
    """
    if entry is None:
        return []
    found = []
    for item in _items(entry[1]) or [entry[1]]:
        wanted = _text(_mapping(item)["path"][1]) if "path" in _mapping(item) else _text(item)
        path = posixpath.normpath(posixpath.join(posixpath.dirname(compose), wanted))
        if not wanted or Path(path).is_absolute() or (root / path).exists():
            continue
        example = next((path + suffix for suffix in rules["example_suffixes"] if project_file(root, path + suffix)), "")
        try:
            lines = (root / example).read_text(encoding="utf-8").splitlines() if example else []
        except (OSError, UnicodeDecodeError):
            continue
        for number, text in enumerate(lines, start=1):
            key, separator, value = text.strip().partition("=")
            if separator and not key.startswith("#"):
                found.append((key.strip(), Setting(value.strip().strip("\"'"), example, number, True, True)))
    return found


def _config_maps(documents: list, rules: dict) -> dict:
    """(Namespace, name) -> [(folder, {setting: (value, line, file)})]."""
    maps: dict = {}
    for name, document in documents:
        if _text(_value(document, "kind")) != rules["config_kind"]:
            continue
        data = {key: (_text(value), line, name) for key, (line, value) in _mapping(_value(document, "data")).items()}
        namespace = _text(_value(document, "metadata", "namespace")) or "default"
        key = (namespace, _text(_value(document, "metadata", "name")))
        maps.setdefault(key, []).append((posixpath.dirname(name), data))
    return maps


def _config_map(maps: dict, namespace: str, name: str, folder: str) -> dict:
    """The map of that name in the same folder, else the only one there is."""
    found = maps.get((namespace, name), [])
    near = [data for where, data in found if where == folder]
    if len(near) == 1:
        return near[0]
    return found[0][1] if len(found) == 1 else {}


def _mounted_paths(containers: list) -> dict[str, set[str]]:
    """Collect every static mount of a volume. An empty path mounts the whole volume."""
    mounted: dict[str, set[str]] = {}
    for container in containers:
        for mount in _items(_value(_mapping(container), "volumeMounts")):
            fields = _mapping(mount)
            name = _text(_value(fields, "name"))
            expression = _text(_value(fields, "subPathExpr"))
            if not name or "$(" in expression:
                continue
            path = expression or _text(_value(fields, "subPath"))
            mounted.setdefault(name, set()).add(posixpath.normpath(path) if path else ".")
    return mounted


def _mounted_keys(reference: dict, entries: dict, paths: set[str]) -> set[str]:
    """Match subPath against the projected file path, which items can rename."""
    items = _items(_value(reference, "items"))
    projected = [(key, key) for key in entries]
    if items:
        projected = []
        for item in items:
            fields = _mapping(item)
            projected.append((_text(_value(fields, "key")), _text(_value(fields, "path"))))
    return {key for key, path in projected
            if path and any(base == "." or path == base or path.startswith(base + "/") for base in paths)}


def _kubernetes(result: Deployment, name: str, document: dict, maps: dict, rules: dict) -> None:
    if _text(_value(document, "kind")) not in rules["workload_kinds"]:
        return
    namespace = _text(_value(document, "metadata", "namespace")) or "default"
    workload = _text(_value(document, "metadata", "name"))
    if not workload:
        return
    settings = result.workloads.setdefault((namespace, workload), [])
    folder = posixpath.dirname(name)
    pod = _mapping(_value(document, "spec", "template", "spec"))
    containers = [container for key in ("containers", "initContainers") for container in _items(_value(pod, key))]
    mounted = _mounted_paths(containers)
    for volume in _items(_value(pod, "volumes")):
        fields = _mapping(volume)
        reference = _mapping(_value(fields, "configMap"))
        paths = mounted.get(_text(_value(fields, "name")))
        if paths and "name" in reference:
            entries = _config_map(maps, namespace, _text(reference["name"][1]), folder)
            keys = _mounted_keys(reference, entries, paths)
            for key, (value, line, where) in entries.items():
                if key not in keys:
                    continue
                for offset, text in enumerate(value.split("\n"), start=1 if "\n" in value else 0):
                    if not text.lstrip().startswith(("#", "//")):
                        settings.append((key, Setting(text, where, line + offset, False)))
    for container in containers:
        entry = _mapping(container)
        for key in rules["command_keys"]:
            for item in _items(entry[key][1]) if key in entry else []:
                settings.append((key, Setting(_text(item), name, item.start_mark.line + 1, False)))
        for item in _items(entry["env"][1]) if "env" in entry else []:
            variable = _mapping(item)
            key = _text(_value(variable, "name"))
            line = variable["name"][0] if "name" in variable else item.start_mark.line + 1
            if "value" in variable:
                settings.append((key, Setting(_text(variable["value"][1]), name, line, False)))
                continue
            reference = _mapping(_value(variable, "valueFrom", "configMapKeyRef"))
            found = _config_map(maps, namespace, _text(_value(reference, "name")), folder).get(_text(_value(reference, "key")))
            if found:
                settings.append((key, Setting(found[0], name, line, False)))
        for item in _items(entry["envFrom"][1]) if "envFrom" in entry else []:
            reference = _mapping(_value(_mapping(item), "configMapRef"))
            if "name" not in reference:
                continue
            for key, (value, _, _) in _config_map(maps, namespace, _text(reference["name"][1]), folder).items():
                settings.append((key, Setting(value, name, reference["name"][0], True)))


def setting_reads(root: Path, files: list[str]) -> list[tuple[str, str, int]]:
    """(file, setting name, line) for every place where code reads a setting, by each language's own rules."""
    found = []
    patterns = languages().env_reads
    for name in files:
        wanted = patterns.get(suffix_of(name))
        if not wanted:
            continue
        try:
            text = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for pattern in wanted:
            found += [(name, match.group("name"), text.count("\n", 0, match.start("name")) + 1) for match in pattern.finditer(text)]
    return sorted(set(found))


def framework_settings() -> dict[str, set[str]]:
    """Framework -> the settings it reads by itself, as the extensions say."""
    found: dict[str, set[str]] = {}
    for extension in extensions():
        for framework, names in extension.rules.get("framework_settings", {}).items():
            found.setdefault(framework, set()).update(names)
    return found


def addressed(value: str, patterns: list[re.Pattern]) -> list[tuple[str, int | None]]:
    """The hosts a setting's value points to, each with its port when one is written."""
    return [(match.group("host"), int(match.group("port")) if match.group("port") else None)
            for pattern in patterns for match in pattern.finditer(value)]


def bare_address(name: str, value: str, endings: list[str]) -> str:
    """A setting such as REDIS_HOST whose value is only a name."""
    return value if name.endswith(tuple(endings)) and re.fullmatch(r"[A-Za-z][\w-]*", value) else ""


def workload_part(name: str, names: dict[str, set[str]], namespace: str | None = None) -> str:
    hostname = name.removesuffix(".cluster.local") if name.endswith(".svc.cluster.local") else name
    if namespace is not None and "." not in hostname:
        hostname = f"{hostname}.{namespace}.svc"
    found = names.get(slugify(hostname), set())
    return next(iter(found)) if len(found) == 1 else ""
