"""Extensions: a folder with extension.json (manifest and rules) and, if needed, parser.py.

Built-in extensions live next to this file. The user's own live in ~/.stackscope/extensions
(or STACKSCOPE_HOME/extensions). Code is never loaded from the project being scanned.
Manifests are read and checked first; a parser is imported only when a file needs it.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from types import ModuleType

from .. import __version__
from ..config import MANIFEST


BUILT_IN = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Extension:
    name: str
    order: int
    files: dict
    rules: dict
    folder: Path
    title: str = ""
    type: str = ""
    facts: tuple = ()
    detect: dict = field(default_factory=dict)
    connection: dict = field(default_factory=dict)
    icon: str | None = None
    language: dict = field(default_factory=dict)
    messaging: dict = field(default_factory=dict)

    @property
    def has_parser(self) -> bool:
        return (self.folder / "parser.py").is_file()

    @property
    def parser(self) -> ModuleType:
        return _import_parser(self.name, self.folder / "parser.py")

    @property
    def scan(self):
        return self.parser.scan if self.has_parser else None

    @property
    def resolve(self):
        return getattr(self.parser, "resolve", None) if self.has_parser else None


def matches_file(rule: dict, relative: str, root_name: str) -> bool:
    """Whether an extension's manifest selects this project-relative file."""
    relative = relative.lower()
    name = relative.rsplit("/", 1)[-1]
    return bool(
        rule
        and ("names" not in rule or name in rule["names"])
        and ("suffixes" not in rule or name.endswith(tuple(rule["suffixes"])))
        and ("name_patterns" not in rule or any(re.search(pattern, name) for pattern in rule["name_patterns"]))
        and ("path_contains" not in rule or any(part in relative or part == root_name.lower()
                                                 for part in rule["path_contains"]))
        and not any(part in relative for part in rule.get("path_excludes", []))
        and ("name_contains" not in rule or any(part in name for part in rule["name_contains"]))
    )


def check(folder: Path) -> list[str]:
    """What is wrong with an extension folder. An empty list means it can be loaded."""
    try:
        data = json.loads((folder / "extension.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [f"extension.json cannot be read: {error}"]

    if not isinstance(data, dict):
        return ["extension.json must contain an object"]
    problems = [f"missing field: {key}" for key in MANIFEST["required"] if key not in data]
    known = set(MANIFEST["required"]) | set(MANIFEST["optional"])
    problems += [f"unknown field: {key}" for key in data if key not in known]
    if problems:
        return problems

    if data["name"] != folder.name or not re.match(MANIFEST["name_pattern"], data["name"]):
        problems.append("name must be lower case and the same as the folder name")
    if not re.match(MANIFEST["version_pattern"], str(data["version"])):
        problems.append("version must look like 1.0.0")
    if data["type"] not in MANIFEST["types"]:
        problems.append(f"type must be one of: {', '.join(MANIFEST['types'])}")
    wanted = re.match(MANIFEST["requires_pattern"], str(data["requires"]))
    if not wanted:
        problems.append("requires must look like >=0.2.0")
    elif _numbers(__version__) < _numbers(wanted.group(1)):
        problems.append(f"needs stackscope {data['requires']}, this is {__version__}")
    if (folder / "parser.py").is_file() and not ("files" in data and "order" in data):
        problems.append("a parser needs the files and order fields")
    if not ((folder / "parser.py").is_file() or "detect" in data or "facts" in data or "language" in data
            or "messaging" in data):
        problems.append("an extension needs a parser, detect, facts, language or messaging")
    if "facts" in data and "files" not in data:
        problems.append("facts need the files field")
    if "order" in data and type(data["order"]) is not int:
        problems.append("order must be an integer")
    if "icon" in data and (not isinstance(data["icon"], str) or not data["icon"].endswith(".svg")):
        problems.append("icon must be a relative SVG path")
    if "language" in data:
        problems += _language_problems(data["language"])
    if "messaging" in data:
        problems += _messaging_problems(data["messaging"])
    connection = data.get("connection", {})
    if not isinstance(connection, dict):
        problems.append("connection must be an object")
    else:
        if "protocol" in connection and not isinstance(connection["protocol"], str):
            problems.append("connection protocol must be a string")
        if "port" in connection and (type(connection["port"]) is not int or not 1 <= connection["port"] <= 65535):
            problems.append("connection port must be an integer between 1 and 65535")
    return problems


def _language_problems(language: object) -> list[str]:
    """What is wrong with the language field: what the extension says about the files of a language."""
    if not isinstance(language, dict):
        return ["language must be an object"]
    problems = [f"unknown language field: {key}" for key in language if key not in MANIFEST["language_fields"]]
    if "types" in language:
        types = language["types"]
        if not (isinstance(types, dict) and types and all(
                isinstance(key, str) and key.startswith(".") and isinstance(value, str) for key, value in types.items())):
            problems.append("language types must map file endings such as .py to a name")
        if language.get("kind") not in MANIFEST["language_kinds"]:
            problems.append(f"language kind must be one of: {', '.join(MANIFEST['language_kinds'])}")
    if "names" in language:
        names = language["names"]
        if not (isinstance(names, dict) and all(isinstance(key, str) and isinstance(value, str) for key, value in names.items())):
            problems.append("language names must map a file name to what it is called")
        if language.get("kind") not in MANIFEST["language_kinds"]:
            problems.append(f"language kind must be one of: {', '.join(MANIFEST['language_kinds'])}")
    for field_name in ("declarations", "paths"):
        for rule in language.get(field_name, []):
            problems += _pattern_problems(f"language {field_name}", rule.get("pattern"))
    for rule in language.get("member_imports", []):
        for key in ("pattern", "declares"):
            problems += _pattern_problems(f"language member_imports {key}", rule.get(key))
    for rule in language.get("aliases", []):
        problems += _pattern_problems("language aliases", rule.get("pattern"))
    for rule in language.get("declarations", []):
        if rule.get("scope") not in MANIFEST["declaration_scopes"]:
            problems.append(f"declaration scope must be one of: {', '.join(MANIFEST['declaration_scopes'])}")
    for key in ("env_reads", "address_calls", "constants"):
        for pattern in language.get(key, []):
            problems += _pattern_problems(f"language {key}", pattern)
    if "end_comment" in language:
        problems += _pattern_problems("language end_comment", language["end_comment"])
    comments = language.get("comments", {})
    if comments and not (comments.get("line") or comments.get("block")):
        problems.append("language comments need line or block marks")
    if comments and not (language.get("types") or comments.get("suffixes") or comments.get("names")):
        problems.append("language comments need file endings or names")
    return problems


def _messaging_problems(messaging: object) -> list[str]:
    """What is wrong with the messaging field: how code writes to, reads from and creates the topics of a broker."""
    if not isinstance(messaging, dict):
        return ["messaging must be an object"]
    known = [*MANIFEST["messaging_fields"], *MANIFEST["messaging_text_fields"]]
    problems = [f"unknown messaging field: {key}" for key in messaging if key not in known]
    problems += [f"messaging {key} must be a text" for key in MANIFEST["messaging_text_fields"]
                 if key in messaging and not isinstance(messaging[key], str)]
    problems +=[f"messaging {key} must be a list" for key in MANIFEST["messaging_fields"] if not isinstance(messaging.get(key), list)]
    for key in ("publishes", "consumes", "declares"):
        for pattern in messaging.get(key, []) if isinstance(messaging.get(key), list) else []:
            problems += _pattern_problems(f"messaging {key}", pattern)
    return problems


def _pattern_problems(where: str, pattern: object) -> list[str]:
    try:
        re.compile(pattern)
    except (re.error, TypeError):
        return [f"{where}: the pattern is missing or does not compile"]
    return []


def extensions() -> tuple[Extension, ...]:
    """All usable extensions, in the order they read a project."""
    home = os.environ.get("STACKSCOPE_HOME") or str(Path.home() / ".stackscope")
    return _load(Path(home) / "extensions", os.environ.get(MANIFEST["allow_code_variable"]) == "1")


@lru_cache(maxsize=None)
def _load(user_directory: Path, allow_code: bool) -> tuple[Extension, ...]:
    found: dict[str, Extension] = {}
    for root in (BUILT_IN, user_directory):
        if not root.is_dir():
            continue
        for manifest in sorted(root.glob("*/extension.json")):
            folder = manifest.parent
            problems = check(folder)
            if root != BUILT_IN and (folder / "parser.py").is_file() and not allow_code:
                problems.append(f"contains code; set {MANIFEST['allow_code_variable']}=1 to allow it")
            if problems:
                if root == BUILT_IN:
                    raise ValueError(f"{folder.name}: {'; '.join(problems)}")
                print(f"stackscope: extension {folder.name} skipped: {'; '.join(problems)}", file=sys.stderr)
                continue
            data = json.loads(manifest.read_text(encoding="utf-8"))
            found[folder.name] = Extension(
                folder.name, data.get("order", 0), data.get("files", {}), data.get("rules", {}), folder,
                data["title"], data["type"], tuple(data.get("facts", [])), data.get("detect", {}),
                data.get("connection", {}), data.get("icon"), data.get("language", {}),
                data.get("messaging", {}),
            )
    return tuple(sorted(found.values(), key=lambda item: (item.order, item.name)))


@lru_cache(maxsize=None)
def _import_parser(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"stackscope_extension_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))
