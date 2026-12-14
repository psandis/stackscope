"""Who writes to and reads from which topic of a message broker. Rules are in config/messaging.json.

A topic name is taken from the code or the settings only: a quoted name, a constant or a property
with one value. A name that cannot be worked out is reported with its line, never guessed.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from pathlib import Path

from ..config.loader import _load
from .file_types import is_left_out, kind_of, without_comments


RULES = _load("messaging.json")
_CONSTANTS = [re.compile(pattern) for pattern in RULES["constants"]]
_PROPERTY = re.compile(RULES["property_line"], re.MULTILINE)


@dataclass(frozen=True)
class Use:
    broker: str
    role: str  # writes, reads, declares
    topic: str  # empty when the name cannot be worked out
    file: str
    line: int


def find_messaging(root: Path, files: list[str]) -> list[Use]:
    texts: dict[str, str] = {}
    for name in files:
        if kind_of(name) not in ("code", "config") or is_left_out(name):
            continue
        try:
            texts[name] = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
    names = _Names(texts)
    found: set[Use] = set()
    for broker, rules in RULES["brokers"].items():
        for name, text in texts.items():
            code = kind_of(name) == "code"
            if code and not any(marker in text for marker in rules["uses_it"]):
                continue
            for role in ("writes", "reads", "declares"):
                if not code and role != "declares":
                    continue
                for pattern in rules[role]:
                    for match in re.finditer(pattern, text):
                        line = text.count("\n", 0, match.start()) + 1
                        for expression in _arguments(text, match.end()):
                            # In a command the topic is written as it is, without quotes.
                            topic = names.value(expression if code else f'"{expression.strip(chr(34) + chr(39))}"', name)
                            # An object or a record built elsewhere is not a topic name.
                            if topic is not None:
                                found.add(Use(broker, role, topic, name, line))
    return sorted(found, key=lambda use: (use.broker, use.topic, use.role, use.file, use.line))


def _arguments(text: str, start: int) -> list[str]:
    """The first argument that starts at this place; a list gives each of its items."""
    rest = text[start:start + 400].lstrip()
    if not rest.startswith(("\"", "'")):
        for wrapper in RULES["list_wrappers"]:
            if rest.startswith(wrapper):
                rest = rest[len(wrapper):].lstrip()
                return _items(rest[1:]) if rest[:1] in ("(", "{") else []
    if rest[:1] in ("[", "{"):
        return _items(rest[1:])
    if not rest.startswith(("\"", "'")):
        word = re.match(r"[\w.-]+(?:\(\))?", rest)
        return [word.group(0)] if word else []
    word = re.match(r"([\"'])(.*?)\1", rest)
    return [word.group(0)] if word else [rest.split()[0]]


def _items(rest: str) -> list[str]:
    body = re.split(r"[\]}]|\)(?![.\w])", rest, maxsplit=1)[0]
    return [item.strip() for item in body.split(",") if item.strip()]


class _Names:
    """What a constant or a property stands for."""

    def __init__(self, texts: dict[str, str]) -> None:
        self.local: dict[str, dict[str, set[str]]] = {}
        self.shared: dict[str, set[str]] = {}
        self.properties: dict[str, set[str]] = {}
        for name, text in texts.items():
            if kind_of(name) == "code":
                for pattern in _CONSTANTS:
                    for match in pattern.finditer(text):
                        self.local.setdefault(name, {}).setdefault(match.group("name"), set()).add(match.group("value"))
                        self.shared.setdefault(match.group("name"), set()).add(match.group("value"))
            else:
                for match in _PROPERTY.finditer(text):
                    self.properties.setdefault(match.group("name"), set()).add(match.group("value"))

    def value(self, expression: str, source: str) -> str | None:
        """The topic name, "" when it cannot be worked out, None when this is not a name at all."""
        if expression[:1] in ("\"", "'"):
            quoted = expression[1:-1]
            placeholder = re.fullmatch(r"\$\{([\w.-]+)(?::([\w.-]+))?\}", quoted)
            if placeholder:
                return _one(self.properties.get(placeholder.group(1), set())) or placeholder.group(2) or ""
            return quoted if re.fullmatch(r"[\w.-]+", quoted) else ""
        for suffix in RULES["name_calls"]:
            expression = expression.removesuffix(suffix)
        if "(" in expression or not re.fullmatch(r"[A-Za-z_][\w.]*", expression):
            return None
        *owner, last = expression.split(".")
        files = [item for item in self.local if owner and posixpath.splitext(posixpath.basename(item))[0] == owner[-1]]
        for found in (self.local.get(files[0], {}) if len(files) == 1 else self.local.get(source, {}), self.shared):
            if last in found:
                return _one(found[last]) or ""
        # A variable or constant that looks like a topic is reported; anything else is left alone.
        return "" if "topic" in expression.lower() else None


def _one(values: set[str]) -> str | None:
    return next(iter(values)) if len(values) == 1 else None
