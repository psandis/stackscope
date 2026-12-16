"""Who writes to and reads from which topic of a message broker.

How code writes to a broker is in the broker's extension (its messaging field); how a call writes its
arguments is in config/messaging.json.

A topic name is taken from the code or the settings only: a quoted name, a constant or a property
with one value. A name that cannot be worked out is reported with its line, never guessed.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from pathlib import Path

from ..config.loader import _load
from ..extensions import extensions
from ..model import Blueprint
from ..model.vocabulary import COMPONENT, EVIDENCE, FILE, LINK, META
from .file_types import is_left_out, kind_of, suffix_of, without_comments
from .languages import languages
from .projects import project_lookup


RULES = _load("messaging.json")
SYNTAX = RULES["syntax"]
_QUOTES = tuple(SYNTAX["quotes"])
_CONSTANTS = [re.compile(pattern) for pattern in RULES["constants"]]
_PROPERTY = re.compile(RULES["property_line"], re.MULTILINE)
_WORD = re.compile(SYNTAX["word"])
_LIST_END = re.compile(SYNTAX["list_end"])
_ARGUMENT_END = re.compile(SYNTAX["argument_end"])
_CONTINUATION = tuple(SYNTAX["continuation"])
_PLACEHOLDER = re.compile(SYNTAX["placeholder"])
_NAME = re.compile(SYNTAX["name"])
_IDENTIFIER = re.compile(SYNTAX["identifier"])


def _quoted(word: str) -> str:
    """A word written without quotes, as in a command, takes the first kind of quote."""
    return f"{_QUOTES[0]}{word.strip(''.join(_QUOTES))}{_QUOTES[0]}"


@dataclass(frozen=True)
class Use:
    broker: str
    role: str  # writes, reads, declares
    topic: str  # empty when the name cannot be worked out
    file: str
    line: int


def brokers() -> dict[str, dict]:
    """Broker technology -> what its extension says: title and how code writes, reads and creates topics."""
    return {item.name: {"title": item.title, **item.messaging} for item in extensions() if item.messaging}


def parsed_messaging(blueprint: Blueprint) -> list[Use]:
    """The same uses, as the parsers of the extensions found them: the topics they added and who writes to and
    reads from each. A topic a parser could not name has an empty name. What the model itself added is left out."""
    broker_of = {rules["topic_technology"]: broker for broker, rules in brokers().items() if "topic_technology" in rules}
    found = []
    for item in blueprint.relationships:
        if item.type not in (LINK.writes, LINK.reads) or META.created in item.metadata:
            continue
        topic = blueprint.components.get(item.target if item.type == LINK.writes else item.source)
        where = item.metadata.get(META.source_path)
        if topic is None or topic.type != COMPONENT.topic or topic.technology not in broker_of or not where:
            continue
        found.append(Use(broker_of[topic.technology], item.type, topic.name, where, int(item.metadata.get(META.line, 0))))
    for item in blueprint.evidence:
        details = item["details"]
        if item["kind"] != EVIDENCE.runtime_topic or details.get("technology") not in broker_of:
            continue
        line = str(details.get("source", "")).rpartition(":")[2]
        found.append(Use(broker_of[details["technology"]], details["direction"], "", item["source_path"],
                         int(line) if line.isdigit() else 0))
    return found


def find_messaging(root: Path, files: list[str]) -> list[Use]:
    texts: dict[str, str] = {}
    for name in files:
        if kind_of(name) not in (FILE.code, FILE.config) or is_left_out(name):
            continue
        try:
            texts[name] = without_comments(name, (root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
    names = _Names(texts, project_lookup(root))
    found: set[Use] = set()
    for broker, rules in brokers().items():
        for name, text in texts.items():
            code = kind_of(name) == FILE.code
            if code and not any(marker in text for marker in rules["uses_it"]):
                continue
            for role in RULES["roles"]:
                if not code and role != RULES["declaring_role"]:
                    continue
                for pattern in rules[role]:
                    for match in re.finditer(pattern, text):
                        line = text.count("\n", 0, match.start()) + 1
                        for expression in _arguments(text, match.end()):
                            # In a command the topic is written as it is, without quotes.
                            topic = names.value(expression if code else _quoted(expression), name)
                            # An object or a record built elsewhere is not a topic name.
                            if topic is not None:
                                found.add(Use(broker, role, topic, name, line))
    return sorted(found, key=lambda use: (use.broker, use.topic, use.role, use.file, use.line))


def _arguments(text: str, start: int) -> list[str]:
    """The first argument that starts at this place; a list gives each of its items."""
    rest = text[start:start + RULES["window"]].lstrip()
    if not rest.startswith(_QUOTES):
        for wrapper in RULES["list_wrappers"]:
            if rest.startswith(wrapper):
                rest = rest[len(wrapper):].lstrip()
                return _items(rest[1:]) if rest[:1] in SYNTAX["call_open"] else []
    if rest[:1] in SYNTAX["list_open"]:
        return _items(rest[1:])
    if not rest.startswith(_QUOTES):
        word = _WORD.match(rest)
        return [word.group(0)] if word else []
    word = re.match(rf"([{re.escape(''.join(SYNTAX['quotes']))}])(.*?)\1", rest)
    if word is None:
        return [rest.split()[0]]
    if rest[word.end():].lstrip().startswith(_CONTINUATION):
        # "orders-" + region: the rest of the name is made when the program runs, so the whole
        # expression is given, and it is not a name.
        return [_ARGUMENT_END.split(rest, maxsplit=1)[0].strip()]
    return [word.group(0)]


def _items(rest: str) -> list[str]:
    body = _LIST_END.split(rest, maxsplit=1)[0]
    return [item.strip() for item in body.split(SYNTAX["separator"]) if item.strip()]


class _Names:
    """What a constant or a property stands for."""

    def __init__(self, texts: dict[str, str], project_of) -> None:
        self.local: dict[str, dict[str, set[str]]] = {}
        self.shared: dict[object, dict[str, set[str]]] = {}  # project -> name -> values; projects stay apart
        self.properties: dict[str, set[str]] = {}
        self.project_of = project_of
        for name, text in texts.items():
            if kind_of(name) != FILE.code:
                for match in _PROPERTY.finditer(text):
                    self.properties.setdefault(match.group("name"), set()).add(match.group("value"))
        for name, text in texts.items():
            if kind_of(name) == FILE.code:
                self._constants(name, text)

    def _constants(self, name: str, text: str) -> None:
        """The names a file gives a fixed value, its own language's ways included."""
        local = self.local.setdefault(name, {})
        aliases = []
        for pattern in [*languages().constants.get(suffix_of(name), []), *_CONSTANTS]:
            for match in pattern.finditer(text):
                found = match.groupdict()
                if found.get("alias"):
                    aliases.append((found["name"], found["alias"]))
                    continue
                if found["name"] in local and not found.get("setting"):
                    continue
                # What a settings file gives the variable is used instead of the default written in the code.
                set_to = self.properties.get(found.get("setting") or "", set())
                local.setdefault(found["name"], set()).add(next(iter(set_to)) if len(set_to) == 1 else found["value"])
        for target, source in aliases:
            if source in local:
                local.setdefault(target, set()).update(local[source])
        shared = self.shared.setdefault(self.project_of(name, False), {})
        for found, values in local.items():
            shared.setdefault(found, set()).update(values)

    def value(self, expression: str, source: str) -> str | None:
        """The topic name, "" when it cannot be worked out, None when this is not a name at all."""
        if expression[:1] in SYNTAX["quotes"]:
            quoted = expression[1:-1]
            placeholder = _PLACEHOLDER.fullmatch(quoted)
            if placeholder:
                return _one(self.properties.get(placeholder.group(1), set())) or placeholder.group(2) or ""
            return quoted if _NAME.fullmatch(quoted) else ""
        for suffix in RULES["name_calls"]:
            expression = expression.removesuffix(suffix)
        if SYNTAX["call_mark"] in expression or not _IDENTIFIER.fullmatch(expression):
            return None
        *owner, last = expression.split(".")
        files = [item for item in self.local if owner and posixpath.splitext(posixpath.basename(item))[0] == owner[-1]]
        for found in (self.local.get(files[0], {}) if len(files) == 1 else self.local.get(source, {}), self.shared.get(self.project_of(source, False), {})):
            if last in found:
                return _one(found[last]) or ""
        # A variable or constant that looks like a topic is reported; anything else is left alone.
        return "" if any(word in expression.lower() for word in RULES["name_words"]) else None


def _one(values: set[str]) -> str | None:
    return next(iter(values)) if len(values) == 1 else None
