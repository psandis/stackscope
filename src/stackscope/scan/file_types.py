"""The one list of file types, from the language extensions. Every part that needs to know a type asks here."""

from __future__ import annotations

import fnmatch
import posixpath

from ..config import CONFIG
from ..config.loader import _load
from .languages import languages


_INVENTORY_RULES = _load("inventory.json")


def is_secret(name: str) -> bool:
    base = posixpath.basename(name)
    return (any(fnmatch.fnmatch(base, pattern) for pattern in _INVENTORY_RULES["secret_files"])
            and not any(fnmatch.fnmatch(base, pattern) for pattern in _INVENTORY_RULES["secret_exceptions"]))


def suffix_of(name: str) -> str:
    return posixpath.splitext(posixpath.basename(name))[1].lower()


def kind_of(name: str) -> str:
    """code, config, data, documentation, or nothing for a type that is not listed."""
    found = languages()
    return (found.by_name.get(posixpath.basename(name)) or found.by_suffix.get(suffix_of(name), ("", "")))[0]


def type_of(name: str) -> str:
    found = languages()
    return (found.by_name.get(posixpath.basename(name))
            or found.by_suffix.get(suffix_of(name), ("", suffix_of(name) or posixpath.basename(name))))[1]


def without_comments(name: str, text: str) -> str:
    """The text without its comments. Every line stays, so line numbers hold. A comment names nothing.

    A comment mark inside a quoted string is not a comment: "http://x" keeps its two slashes.
    """
    base, suffix = posixpath.basename(name), suffix_of(name)
    rules = [rule for rule in languages().comments if suffix in rule["suffixes"] or base in rule.get("names", [])]
    if not rules:
        return text
    syntax = {
        "marks": [(mark, rule.get("spaced", False)) for rule in rules for mark in rule.get("line", [])],
        "blocks": [pair for rule in rules for pair in rule.get("block", [])],
        "keep": tuple(prefix for rule in rules for prefix in rule.get("keep", [])),
        "quotes": {quote for rule in rules for quote in rule.get("quotes", [])},
    }
    lines, closing = [], ""
    for line in text.split("\n"):
        kept, closing = _strip_line(line, closing, syntax)
        lines.append(kept)
    return "\n".join(lines)


def _strip_line(line: str, closing: str, syntax: dict) -> tuple[str, str]:
    """One line without its comments, and the mark that ends the block comment that is still open."""
    kept: list[str] = []
    quote, i = "", 0
    while i < len(line):
        if closing:
            end = line.find(closing, i)
            if end < 0:
                return "".join(kept), closing
            i, closing = end + len(closing), ""
            # A block comment between two words must not join them.
            if kept and i < len(line) and not kept[-1].isspace() and not line[i].isspace():
                kept.append(" ")
            continue
        char = line[i]
        if quote:
            kept.append(char)
            if char == "\\" and i + 1 < len(line):
                kept.append(line[i + 1])
                i += 1
            elif char == quote:
                quote = ""
            i += 1
            continue
        opened = next(((start, end) for start, end in syntax["blocks"] if line.startswith(start, i)), None)
        if opened is not None:
            closing, i = opened[1], i + len(opened[0])
            continue
        if _starts_comment(line, i, syntax):
            break
        if char in syntax["quotes"]:
            quote = char
        kept.append(char)
        i += 1
    return "".join(kept), closing


def _starts_comment(line: str, i: int, syntax: dict) -> bool:
    """Whether a comment that runs to the end of the line begins at this place."""
    if syntax["keep"] and line.startswith(syntax["keep"], i):
        return False
    return any(line.startswith(mark, i) and (not spaced or i == 0 or line[i - 1].isspace()) for mark, spaced in syntax["marks"])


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
    return suffix.lower() in languages().by_suffix
