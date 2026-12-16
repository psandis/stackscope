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

from ..extensions import extensions
from .file_types import suffix_of, without_comments
from .languages import languages
from ..utils import slugify


@dataclass
class Setting:
    value: str
    file: str
    line: int
    shared: bool  # it came with a whole map of settings, not written for this workload


@dataclass
class Deployment:
    workloads: dict = field(default_factory=dict)  # workload name -> [(setting name, Setting)]
    files: set = field(default_factory=set)  # the files that were read and understood
    mounts: dict = field(default_factory=dict)  # file of the project -> the compose service it is mounted into


def read_deployment(root: Path, files: list[str], rules: dict) -> Deployment:
    """Every workload of the Compose and Kubernetes files with the settings it is given."""
    result = Deployment()
    documents = []
    for name in files:
        if not name.endswith(tuple(rules["suffixes"])):
            continue
        try:
            text = (root / name).read_text(encoding="utf-8")
            found = [node for node in yaml.compose_all(text, Loader=yaml.SafeLoader) if isinstance(node, yaml.MappingNode)]
        except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError):
            continue  # a template, or not YAML: the line based reading still looks at it
        documents += [(name, _mapping(node)) for node in found]
    maps = _config_maps(documents, rules)
    for name, document in documents:
        if "services" in document and "kind" not in document:
            result.files.add(name)
            _compose(result, name, document)
        elif "kind" in document and "apiVersion" in document:
            result.files.add(name)
            _kubernetes(result, name, document, maps, rules)
    return result


def _mapping(node) -> dict:
    """Key -> (line of the key, value node). Merge keys bring in the mapping they name."""
    found: dict = {}
    if not isinstance(node, yaml.MappingNode):
        return found
    for key, value in node.value:
        if isinstance(key, yaml.ScalarNode) and key.value == "<<":
            for merged in value.value if isinstance(value, yaml.SequenceNode) else [value]:
                for inner, item in _mapping(merged).items():
                    found.setdefault(inner, item)
        elif isinstance(key, yaml.ScalarNode):
            found[key.value] = (key.start_mark.line + 1, value)
    return found


def _value(mapping: dict, *path: str):
    """The node at a path of keys, or None."""
    node = None
    for key in path:
        if key not in mapping:
            return None
        node = mapping[key][1]
        mapping = _mapping(node)
    return node


def _items(node) -> list:
    return node.value if isinstance(node, yaml.SequenceNode) else []


def _text(node) -> str:
    return node.value if isinstance(node, yaml.ScalarNode) else ""


def _compose(result: Deployment, name: str, document: dict) -> None:
    for service, (_, node) in _mapping(document["services"][1]).items():
        settings = result.workloads.setdefault(service, [])
        volumes = _mapping(node).get("volumes")
        for item in _items(volumes[1]) if volumes else []:
            entry = _mapping(item)
            source = _text(entry["source"][1]) if "source" in entry else _text(item).partition(":")[0]
            if source.startswith("."):
                result.mounts[posixpath.normpath(posixpath.join(posixpath.dirname(name), source))] = service
        environment = _mapping(node).get("environment")
        if environment is None:
            continue
        for key, (line, value) in _mapping(environment[1]).items():
            settings.append((key, Setting(_text(value), name, line, False)))
        for item in _items(environment[1]):
            key, _, value = _text(item).partition("=")
            settings.append((key, Setting(value, name, item.start_mark.line + 1, False)))


def _config_maps(documents: list, rules: dict) -> dict:
    """Name of a config map -> [(folder, {setting: (value, line, file)})]."""
    maps: dict = {}
    for name, document in documents:
        if _text(_value(document, "kind")) != rules["config_kind"]:
            continue
        data = {key: (_text(value), line, name) for key, (line, value) in _mapping(_value(document, "data")).items()}
        maps.setdefault(_text(_value(document, "metadata", "name")), []).append((posixpath.dirname(name), data))
    return maps


def _config_map(maps: dict, name: str, folder: str) -> dict:
    """The map of that name in the same folder, else the only one there is."""
    found = maps.get(name, [])
    near = [data for where, data in found if where == folder]
    if len(near) == 1:
        return near[0]
    return found[0][1] if len(found) == 1 else {}


def _kubernetes(result: Deployment, name: str, document: dict, maps: dict, rules: dict) -> None:
    if _text(_value(document, "kind")) not in rules["workload_kinds"]:
        return
    settings = result.workloads.setdefault(_text(_value(document, "metadata", "name")), [])
    folder = posixpath.dirname(name)
    for container in _items(_value(document, "spec", "template", "spec", "containers")):
        entry = _mapping(container)
        for item in _items(entry["env"][1]) if "env" in entry else []:
            variable = _mapping(item)
            key = _text(_value(variable, "name"))
            line = variable["name"][0] if "name" in variable else item.start_mark.line + 1
            if "value" in variable:
                settings.append((key, Setting(_text(variable["value"][1]), name, line, False)))
                continue
            reference = _mapping(_value(variable, "valueFrom", "configMapKeyRef"))
            found = _config_map(maps, _text(_value(reference, "name")), folder).get(_text(_value(reference, "key")))
            if found:
                settings.append((key, Setting(found[0], name, line, False)))
        for item in _items(entry["envFrom"][1]) if "envFrom" in entry else []:
            reference = _mapping(_value(_mapping(item), "configMapRef"))
            if "name" not in reference:
                continue
            for key, (value, _, _) in _config_map(maps, _text(reference["name"][1]), folder).items():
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


def workload_part(name: str, names: dict[str, set[str]]) -> str:
    found = names.get(slugify(name), set())
    return next(iter(found)) if len(found) == 1 else ""
