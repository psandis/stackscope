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
    if not ((folder / "parser.py").is_file() or "detect" in data or "facts" in data):
        problems.append("an extension needs a parser, detect or facts")
    if "facts" in data and "files" not in data:
        problems.append("facts need the files field")
    if "order" in data and type(data["order"]) is not int:
        problems.append("order must be an integer")
    if "icon" in data and (not isinstance(data["icon"], str) or not data["icon"].endswith(".svg")):
        problems.append("icon must be a relative SVG path")
    connection = data.get("connection", {})
    if not isinstance(connection, dict):
        problems.append("connection must be an object")
    else:
        if "protocol" in connection and not isinstance(connection["protocol"], str):
            problems.append("connection protocol must be a string")
        if "port" in connection and (type(connection["port"]) is not int or not 1 <= connection["port"] <= 65535):
            problems.append("connection port must be an integer between 1 and 65535")
    return problems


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
                data.get("connection", {}), data.get("icon"),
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
