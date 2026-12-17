"""Which folder node a path belongs to: the overview's boxes are decided here."""

from __future__ import annotations

import posixpath

from ..model import Blueprint
from ..model.vocabulary import FILE
from .file_types import is_left_out, kind_of
from .graph import RULES
from .relations import _folders


def plain(path: str) -> str:
    """A folder such as src holds its parent's code, so it is left out of names."""
    return "/".join(part for part in path.split("/") if part not in RULES["merged_folders"])


def homes(parts: dict, every: list[str]) -> dict[str, str]:
    """Part id -> the folder it lives in: the project's own before a test folder, then the shallowest.

    Two folders can be equally deep, so the name decides last: the same files give the same answer.
    """
    def rank(folder: str) -> tuple:
        return is_left_out(f"{folder}/_"), len(folder), folder

    home: dict[str, str] = {}
    for folder, key in _folders(parts, every).items():
        if key not in home or rank(folder) < rank(home[key]):
            home[key] = folder
    return home


def grouping(blueprint: Blueprint, files: list[str], home: dict):
    """Which folder node a path belongs to, and which folders hold settings only.

    The overview starts from the top folders. The largest is then split into its own folders and
    files, again and again, while the number of boxes stays readable. Nothing is left out: every
    node with several files can be opened in the drawing.
    """
    # A folder that is built into one image is one node, however deep its code lies.
    built = {plain(str(item.metadata["build"])) for item in blueprint.components.values() if item.metadata.get("build")}
    whole = built - {"", "."} | {plain(folder) for folder in home.values() if folder} - {""}
    code = [name for name in files if kind_of(name) == FILE.code] or files
    folder_part = {name: plain(posixpath.dirname(name)) for name in code}

    def inside(folder: str, key: str) -> bool:
        return folder == key or folder.startswith(f"{key}/")

    def top(folder: str) -> str:
        found = next((key for key in sorted(whole, key=len, reverse=True) if inside(folder, key)), None)
        return found or folder.split("/")[0] or "."

    members: dict[str, list[str]] = {}
    for name, folder in folder_part.items():
        members.setdefault(top(folder), []).append(name)
    done = set(whole) | {"."}
    while True:
        for key in sorted(members, key=lambda key: (-len(members[key]), key)):
            if key in done:
                continue
            split: dict[str, list[str]] = {}
            for name in members[key]:
                rest = folder_part[name][len(key):].strip("/")
                split.setdefault(f"{key}/{rest.split('/')[0]}" if rest else key, []).append(name)
            dominant = len(members[key]) > RULES["dominant_share"] * len(code)
            if dominant or len(members) - 1 + len(split) <= RULES["overview_boxes"]:
                done.add(key)
                if list(split) != [key]:
                    del members[key]
                    members.update(split)
                    break
        else:
            break
    keys = sorted(members, key=len, reverse=True)

    def folder_of(path: str, folder: bool = False) -> str:
        where = plain(path if folder else posixpath.dirname(path))
        if not where:
            return "."
        return next((key for key in keys if key != "." and inside(where, key)), where.split("/")[0])

    # A folder with settings and no code is not a node: inside a code folder it belongs to it,
    # elsewhere it is only listed. A project with no code at all keeps its folders.
    with_code = {folder_of(name) for name in files if kind_of(name) == FILE.code}
    settings: dict[str, str] = {}
    for name in files:
        key = folder_of(name)
        if with_code and key not in with_code:
            above = plain(posixpath.dirname(name))
            while "/" in above and above not in with_code:
                above = posixpath.dirname(above)
            settings[posixpath.dirname(name) or "."] = above if above in with_code else ""

    def group(path: str, folder: bool = False) -> str:
        where = (path if folder else posixpath.dirname(path)) or "."
        return settings[where] if where in settings else folder_of(path, folder)

    return group, settings


def open_folders(members: dict, home: dict, group) -> list[str]:
    """Code files shown one by one in the overview, while there is room for them."""
    parts = {group(folder, folder=True) for folder in home.values() if folder}
    room = RULES["overview_boxes"] - len(members)
    opened: list[str] = []
    for key, names in sorted(members.items(), key=lambda item: (-len(item[1]), item[0])):
        code = [name for name in names if kind_of(name) == FILE.code]
        if key not in parts and len(code) > 1 and len(code) - 1 <= room:
            room -= len(code) - 1
            opened += code
    return opened


def same_name(names: list[str]) -> list[list[str]]:
    """Files of one folder that have one name, together."""
    found: dict[str, list[str]] = {}
    for name in sorted(names):
        found.setdefault(posixpath.splitext(name)[0], []).append(name)
    return list(found.values())
