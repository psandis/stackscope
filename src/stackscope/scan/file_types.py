"""The one list of file types, config/files.json. Every part that needs to know a type asks here."""

from __future__ import annotations

import posixpath

from ..config import CONFIG
from ..config.loader import _load


KINDS: dict[str, dict[str, str]] = _load("files.json")
_COMMENTS = _load("comments.json")
_BY_SUFFIX = {suffix: (kind, name) for kind, types in KINDS.items() for suffix, name in types.items()}


def suffix_of(name: str) -> str:
    return posixpath.splitext(posixpath.basename(name))[1].lower()


def kind_of(name: str) -> str:
    """code, config, data, documentation, or nothing for a type that is not listed."""
    return _BY_SUFFIX.get(suffix_of(name), ("", ""))[0]


def type_of(name: str) -> str:
    return _BY_SUFFIX.get(suffix_of(name), ("", suffix_of(name) or posixpath.basename(name)))[1]


def without_comments(name: str, text: str) -> str:
    """The text with its comment lines emptied, so line numbers stay. A comment names nothing.

    Only comments that begin a line are recognised: a marker later on a line may be inside a string.
    """
    base, suffix = posixpath.basename(name), suffix_of(name)
    rules = [rule for rule in _COMMENTS if suffix in rule.get("suffixes", []) or base in rule.get("names", [])]
    if not rules:
        return text
    prefixes = tuple(prefix for rule in rules for prefix in rule.get("line", []))
    blocks = [pair for rule in rules for pair in rule.get("block", [])]
    keep = tuple(prefix for rule in rules for prefix in rule.get("keep", []))
    lines, closing = text.split("\n"), ""
    for number, line in enumerate(lines):
        rest = line.lstrip()
        if not closing:
            closing = next((end for start, end in blocks if rest.startswith(start)), "")
            if not closing:
                if prefixes and rest.startswith(prefixes) and not (keep and rest.startswith(keep)):
                    lines[number] = ""
                continue
            rest = rest[2:]
        _, found, after = rest.partition(closing)
        lines[number] = after if found else ""
        if found:
            closing = ""
    return "\n".join(lines)


def is_left_out(name: str) -> bool:
    """A test, documentation or example folder. Below a source root a folder name is a package name."""
    rule = CONFIG["signal_files"]
    folders = "/".join(part.lower() for part in name.split("/")[:-1])
    for root in rule["source_roots"]:
        before, found, _ = f"/{folders}/".partition(f"/{root}/")
        if found:
            folders = before.strip("/")
            break
    return bool(set(folders.split("/")) & set(rule["skip_directories"]))


def is_known(suffix: str) -> bool:
    return suffix.lower() in _BY_SUFFIX
