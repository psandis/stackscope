"""What the language extensions say about files: their types, comments, declarations and ways of naming files.

An extension of any type may carry a language field (see config/manifest.json). Nothing about a
language is written here: this gathers what the extensions say, once for each set of extensions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..extensions import Extension, extensions


@dataclass
class Languages:
    kinds: dict[str, dict[str, str]] = field(default_factory=dict)  # kind -> file ending -> name
    by_suffix: dict[str, tuple[str, str]] = field(default_factory=dict)  # file ending -> (kind, name)
    constants: dict[str, list[re.Pattern]] = field(default_factory=dict)  # file ending -> how a name gets a fixed value
    by_name: dict[str, tuple[str, str]] = field(default_factory=dict)  # file name -> (kind, what it is called)
    comments: list[dict] = field(default_factory=list)  # {suffixes, names, line, block, keep, spaced, quotes}
    declarations: list[tuple[dict, re.Pattern]] = field(default_factory=list)  # ({suffixes, scope}, pattern)
    paths: list[tuple[dict, re.Pattern]] = field(default_factory=list)  # ({suffixes, bases, drop_trailing}, pattern)
    aliases: list[tuple[list[str], re.Pattern, list[str] | None]] = field(default_factory=list)  # (files, pattern, replace)
    member_imports: list[tuple[dict, re.Pattern, re.Pattern]] = field(default_factory=list)  # (rule, use, declaration)
    root_markers: list[str] = field(default_factory=list)
    end_comments: dict[str, str] = field(default_factory=dict)  # file ending -> pattern of a comment after code
    env_reads: dict[str, list[re.Pattern]] = field(default_factory=dict)  # file ending -> how code reads a setting
    address_calls: dict[str, list[re.Pattern]] = field(default_factory=dict)  # file ending -> how a client is given a server


_CACHE: dict[int, tuple[tuple[Extension, ...], Languages]] = {}


def languages() -> Languages:
    """The languages of the extensions in use. The same object is returned while the extensions are the same."""
    found = extensions()
    cached = _CACHE.get(id(found))
    if cached is None or cached[0] is not found:
        cached = _CACHE[id(found)] = (found, _gather(found))
    return cached[1]


def _gather(found: tuple[Extension, ...]) -> Languages:
    result = Languages()
    for item in found:
        language = item.language
        if not language:
            continue
        types = language.get("types", {})
        for suffix, name in types.items():
            result.kinds.setdefault(language["kind"], {}).setdefault(suffix, name)
            result.by_suffix.setdefault(suffix, (language["kind"], name))
        for name, title in language.get("names", {}).items():
            result.by_name.setdefault(name, (language["kind"], title))
        suffixes = list(types)
        if "comments" in language:
            comments = language["comments"]
            result.comments.append({**comments, "suffixes": comments.get("suffixes", suffixes)})
        for rule in language.get("declarations", []):
            result.declarations.append(({**rule, "suffixes": suffixes}, re.compile(rule["pattern"], re.MULTILINE)))
        for rule in language.get("paths", []):
            result.paths.append(({**rule, "suffixes": suffixes}, re.compile(rule["pattern"], re.MULTILINE)))
        for rule in language.get("member_imports", []):
            result.member_imports.append(({**rule, "suffixes": suffixes}, re.compile(rule["pattern"]), re.compile(rule["declares"], re.MULTILINE)))
        for rule in language.get("aliases", []):
            result.aliases.append((rule["files"], re.compile(rule["pattern"]), rule.get("replace")))
        result.root_markers += [marker for marker in language.get("root_markers", []) if marker not in result.root_markers]
        for pattern in language.get("env_reads", []):
            for suffix in suffixes:
                result.env_reads.setdefault(suffix, []).append(re.compile(pattern))
        for pattern in language.get("address_calls", []):
            for suffix in suffixes:
                result.address_calls.setdefault(suffix, []).append(re.compile(pattern))
        for pattern in language.get("constants", []):
            for suffix in suffixes:
                result.constants.setdefault(suffix, []).append(re.compile(pattern))
        if "end_comment" in language:
            result.end_comments.update({suffix: language["end_comment"] for suffix in suffixes})
    return result
