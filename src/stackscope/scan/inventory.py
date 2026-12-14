"""Every file of a project, and what refers to what. Works the same for any language.

A reference is a piece of text in one file that names another file, folder or package of the
same project. A name that fits more than one target is left out: nothing is guessed.
Settings are in config/inventory.json.
"""

from __future__ import annotations

import fnmatch
import os
import posixpath
import re
import time
from pathlib import Path

from ..config import CONFIG
from ..config.loader import _load
from ..extensions import extensions
from .file_types import is_known, kind_of, suffix_of, type_of, without_comments


RULES = _load("inventory.json")
_PATTERNS = [(re.compile(rule["pattern"], re.MULTILINE), rule["modules"]) for rule in RULES["reference_patterns"]]
_LABELS = [re.compile(pattern, re.MULTILINE) for pattern in RULES["label_patterns"]]
_ALIASES = [(rule["files"], re.compile(rule["pattern"])) for rule in RULES["aliases"]]
_PATHS = [(rule, re.compile(rule["pattern"], re.MULTILINE)) for rule in RULES["paths"]]
_DECLARATIONS = [(rule, re.compile(rule["pattern"], re.MULTILINE)) for rule in RULES["declarations"]]
_NOT_CODE = re.compile(RULES["not_code_pattern"], re.MULTILINE)
_USE = re.compile(RULES["use_pattern"])
_PACKAGE = re.compile(RULES["package_name_pattern"], re.MULTILINE)


def take_inventory(root: str | Path, progress=None) -> dict:
    """Stage 1 counts every file. Stage 2 reads them and reports time left through progress."""
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise ValueError(f"not a directory: {root}")
    files, not_entered = _walk(root_path)
    if progress:
        progress.counted(len(files), sum(size for _, size in files))

    index = _Index([name for name, _ in files])
    manifests = _manifest_names()
    for name, _ in files:
        if posixpath.basename(name) in manifests:
            index.add_package(name, _text(root_path / name) or "")
    for name, _ in files:
        for names, pattern in _ALIASES:
            if posixpath.basename(name) in names:
                index.add_aliases(name, _text(root_path / name) or "", pattern)
        index.add_declarations(name, _text(root_path / name) or "" if suffix_of(name) in index.declaring else "")
    entries, references = [], []
    total, done = sum(size for _, size in files), 0
    started = time.monotonic()
    for number, (name, size) in enumerate(files, start=1):
        kind, text = _read(root_path / name, name, size)
        entry = {"path": name, "bytes": size, "type": type_of(name), "read": kind, "lines": 0}
        if text is not None:
            entry["lines"] = text.count("\n") + 1
            documentation = kind_of(name) == "documentation"
            # Each reference keeps the line and the text it comes from.
            found: dict[str, tuple[int, str]] = {}
            text = without_comments(name, text)
            if kind_of(name) == "config":
                for label in _LABELS:
                    text = label.sub(lambda match: "\n" * match.group(0).count("\n"), text)
            for pattern, modules in [] if documentation else _PATTERNS:
                for match in pattern.finditer(text):
                    target = index.resolve(match.group(1), name, modules)
                    if target and target != name and not name.startswith(f"{target}/"):
                        where = (text.count("\n", 0, match.start(1)) + 1, match.group(1))
                        found[target] = min(where, found.get(target, where))
            index.add_paths(name, text, found)
            index.add_uses(name, text, found)
            references += [[name, target, line, token] for target, (line, token) in found.items()]
        entries.append(entry)
        done += size
        if progress:
            progress.advanced(number, len(files), done, total, time.monotonic() - started)

    return {
        "root": str(root_path),
        "files": entries,
        "not_entered": not_entered,
        "references": sorted(references),
        "seconds": round(time.monotonic() - started, 3),
    }


def folder_links(inventory: dict) -> list[tuple[str, str, int, list]]:
    """References between folders, the strongest first, each with its first reference as evidence."""
    files = {entry["path"] for entry in inventory["files"]}
    links: dict[tuple[str, str], list] = {}
    for reference in inventory["references"]:
        source, target = reference[0], reference[1]
        start = posixpath.dirname(source) or "."
        end = (posixpath.dirname(target) or ".") if target in files else target
        if start != end:
            links.setdefault((start, end), []).append(reference)
    return [(start, end, len(found), found[0]) for (start, end), found in sorted(links.items(), key=lambda item: (-len(item[1]), item[0]))]


def _manifest_names() -> set[str]:
    """Package files: the ones that mark a project, and the ones an extension reads dependencies from."""
    declared = {
        name for extension in extensions() if any(rule["fact"] == "dependency" for rule in extension.facts)
        for name in extension.files.get("names", [])
    }
    return declared | set(CONFIG["project_markers"]["manifest"])


def _walk(root: Path) -> tuple[list[tuple[str, int]], list[str]]:
    """All files with their sizes, and the folders that are not entered."""
    skip = set(CONFIG["ignored_directories"])
    files, not_entered = [], []
    for directory, subdirectories, names in os.walk(root):
        relative = Path(directory).relative_to(root)
        not_entered += [(relative / name).as_posix() for name in subdirectories if name in skip]
        subdirectories[:] = sorted(name for name in subdirectories if name not in skip)
        for name in sorted(names):
            path = Path(directory) / name
            if path.is_file() and not path.is_symlink():
                files.append(((relative / name).as_posix(), path.stat().st_size))
    return files, sorted(not_entered)


def _read(path: Path, name: str, size: int) -> tuple[str, str | None]:
    """How the file was treated, and its text if it was read."""
    base = posixpath.basename(name)
    if any(fnmatch.fnmatch(base, pattern) for pattern in RULES["secret_files"]) and not any(
            fnmatch.fnmatch(base, pattern) for pattern in RULES["secret_exceptions"]):
        return RULES["read_labels"]["secret"], None
    if size > RULES["max_text_bytes"]:
        return RULES["read_labels"]["large"], None
    text = _text(path)
    labels = RULES["read_labels"]
    return (labels["text"], text) if text is not None else (labels["binary"], None)


def _text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[: RULES["binary_probe_bytes"]]:
        return None
    return data.decode("utf-8", errors="replace")


class _Index:
    """Looks up what a piece of text refers to."""

    def __init__(self, files: list[str]) -> None:
        self.files = set(files)
        self.folders = {parent for name in files for parent in _parents(name)}
        self.stems: dict[str, set[str]] = {}
        self.tails: dict[str, set[str]] = {}
        self.packages: dict[str, set[str]] = {}
        self.aliases: list[tuple[str, str, str]] = []  # (folder it applies in, shorthand, what it stands for)
        self.declared: dict[tuple[str, str, str], set[str]] = {}  # (suffix, scope, name) -> files
        self.declaring = {suffix for rule in RULES["declarations"] for suffix in rule["suffixes"]}
        for name in files:
            stem = posixpath.splitext(name)[0]
            self.stems.setdefault(stem, set()).add(name)
            self._add_tails(stem, name)
        for folder in self.folders:
            self._add_tails(folder, folder)

    def _add_tails(self, path: str, target: str) -> None:
        parts = path.split("/")
        for start in range(len(parts) - 1):
            self.tails.setdefault("/".join(parts[start:]), set()).add(target)

    def add_package(self, manifest: str, text: str) -> None:
        match = _PACKAGE.search(text)
        folder = posixpath.dirname(manifest)
        if match:
            self.packages.setdefault(match.group(1), set()).add(folder)

    def add_aliases(self, settings: str, text: str, pattern: re.Pattern) -> None:
        folder = posixpath.dirname(settings)
        for match in pattern.finditer(text):
            alias = match.group("alias").replace("\\\\", "/")
            target = posixpath.normpath(posixpath.join(folder, match.group("target")))
            self.aliases.append((folder, alias, "" if target == "." else f"{target}/"))

    def add_paths(self, source: str, text: str, found: dict) -> None:
        """Ways of naming a file that belong to one language, such as mod in Rust."""
        here, stem = posixpath.dirname(source), posixpath.splitext(posixpath.basename(source))[0]
        for rule, pattern in _PATHS:
            if suffix_of(source) not in rule["suffixes"]:
                continue
            for match in pattern.finditer(text):
                token = match.group(1).replace("::", "/")
                for base in rule["bases"]:
                    folder = base.replace("{stem}", stem).replace("{root}", self._root_of(here))
                    folder = posixpath.join(here, folder) if base in (".", "{stem}") else folder
                    target = self._longest(folder, token, rule.get("drop_trailing", False))
                    if target and target != source:
                        found.setdefault(target, (text.count("\n", 0, match.start(1)) + 1, match.group(1)))
                        break

    def _root_of(self, folder: str) -> str:
        while folder and not any(f"{folder}/{marker}" in self.files for marker in RULES["root_markers"]):
            folder = posixpath.dirname(folder)
        return folder

    def _longest(self, folder: str, token: str, drop_trailing: bool) -> str | None:
        """The file a name points to; trailing items inside the file may be left out."""
        parts = token.split("/")
        while parts:
            path = posixpath.normpath(posixpath.join(folder, *parts)).lstrip("/")
            target = self._path(path)
            if target in self.files:
                return target
            if not drop_trailing:
                return None
            parts.pop()
        return None

    def add_declarations(self, source: str, text: str) -> None:
        for rule, pattern in _DECLARATIONS:
            if suffix_of(source) in rule["suffixes"]:
                for match in pattern.finditer(_code(text, suffix_of(source))):
                    name = next(group for group in match.groups() if group)
                    if name not in RULES["ignored_names"]:
                        scope = posixpath.dirname(source) if rule["scope"] == "folder" else ""
                        self.declared.setdefault((suffix_of(source), scope, name), set()).add(source)

    def add_uses(self, source: str, text: str, found: dict) -> None:
        """Names used without saying where they are, as classes of the same package are in Java."""
        rule = next((rule for rule, _ in _DECLARATIONS if suffix_of(source) in rule["suffixes"]), None)
        if rule is None:
            return
        scope = posixpath.dirname(source) if rule["scope"] == "folder" else ""
        code = _code(text, suffix_of(source))
        for match in _USE.finditer(code):
            targets = set()
            for suffix in rule["suffixes"]:
                targets |= self.declared.get((suffix, scope, match.group(0)), set())
            target = _only(targets)
            if target and target != source and target not in found:
                found[target] = (code.count("\n", 0, match.start()) + 1, match.group(0))

    def resolve(self, token: str, source: str, modules: bool) -> str | None:
        token = token.replace("::", "/").replace("\\", "/").rstrip("/")
        if not token or "://" in token:
            return None
        for folder, alias, target in self.aliases:
            if alias and token.startswith(alias) and (not folder or source.startswith(f"{folder}/")):
                return self._path(f"{target}{token[len(alias):]}".rstrip("/"))
        if token in self.packages:
            return _only(self.packages[token]) or None
        for name, folders in self.packages.items():
            # A path that starts with a package name is looked up inside that package.
            if token.startswith(f"{name}/") and _only(folders) is not None:
                return self._path(posixpath.join(_only(folders), token[len(name) + 1:]))
        # A file named from the root, as a web page does: /src/main.js
        if token.startswith("/"):
            return self._path(posixpath.normpath(token.lstrip("/"))) if is_known(suffix_of(token)) else None
        here = posixpath.dirname(source)
        if token.startswith(".") and (modules or token.startswith(("./", "../"))):
            if not token.startswith(("./", "../")):
                # A relative module written with dots, such as ..model
                level = len(token) - len(token.lstrip("."))
                token = "../" * (level - 1) + "./" + token.lstrip(".").replace(".", "/")
            return self._path(posixpath.normpath(posixpath.join(here, token)))
        if "/" not in token and not (("." in token and modules) or is_known(suffix_of(token))):
            return None
        found = self._path(posixpath.normpath(posixpath.join(here, token))) or self._path(posixpath.normpath(token))
        if found:
            return found
        dotted = token.replace(".", "/") if "/" not in token and modules else token
        return _only(self.tails.get(dotted, set()))

    def _path(self, path: str) -> str | None:
        if path in self.files:
            return path
        # Only a real file ending is dropped: ai.provider is not the file ai.
        stem = posixpath.splitext(path)[0] if is_known(suffix_of(path)) else path
        for candidate in (path, stem):
            found = _only(self.stems.get(candidate, set()))
            if found:
                return found
        for entry in RULES["entry_names"]:
            found = _only(self.stems.get(f"{path}/{entry}", set()))
            if found:
                return found
        return path if path in self.folders else None


def _code(text: str, suffix: str) -> str:
    """Comments, strings and package lines emptied, keeping the line numbers."""
    code = _NOT_CODE.sub(lambda match: "\n" * match.group(0).count("\n"), text)
    end = RULES["end_comments"].get(suffix)
    return re.sub(end, "", code) if end else code


def _only(targets: set[str]) -> str | None:
    return next(iter(targets)) if len(targets) == 1 else None


def _parents(name: str) -> list[str]:
    parts = name.split("/")[:-1]
    return ["/".join(parts[: end + 1]) for end in range(len(parts))]
