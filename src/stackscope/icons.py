"""Icon bank: open icons ship with the package, vendor packs are fetched by the user."""

from __future__ import annotations

import base64
import io
import os
import zipfile
from pathlib import Path, PurePosixPath
from urllib.request import Request, urlopen

from .config import ICONS
from .extensions import extensions


BUNDLED = Path(__file__).with_name("static") / "icons"


def user_icon_directory() -> Path:
    return Path(os.environ.get("STACKSCOPE_HOME") or Path.home() / ".stackscope") / "icons"


def fetch_pack(name: str, accept_terms: bool) -> int:
    """Download a vendor pack from the vendor's own site. Returns the number of SVG files saved."""
    pack = ICONS["packs"][name]
    if not accept_terms:
        raise SystemExit(f"{pack['terms']}\n\nSource: {pack['page']}\nRun again with --accept-terms to download.")
    target = user_icon_directory() / name
    saved = 0
    for url in pack["urls"]:
        request = Request(url, headers={"User-Agent": "stackscope"})
        with urlopen(request, timeout=ICONS["download_timeout"]) as response:
            saved += _extract_svg(response.read(), target)
    return saved


def _vendor_icon(technology: str) -> Path | None:
    for rule in ICONS["resources"]:
        if not technology.startswith(tuple(rule["prefixes"])):
            continue
        directory = user_icon_directory() / rule["pack"]
        match = next(iter(sorted(directory.rglob(rule["file"]))), None) if directory.is_dir() else None
        if match:
            return match
    return None


def _svg_asset(root: Path, name: str | None) -> Path | None:
    if not name:
        return None
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".svg":
        return None
    path = root / relative
    return path if path.is_file() and path.resolve().is_relative_to(root.resolve()) else None


def _extension_icon(technology: str) -> Path | None:
    extension = next((item for item in extensions() if item.name == technology), None)
    if extension is None:
        return None
    return _svg_asset(extension.folder, extension.icon or ICONS["extension_filename"])


def find_icon(technology: str, bundled_fallback: str | None = None) -> Path | None:
    """Resolve icons in the configured order, skipping missing assets."""
    for source in ICONS["precedence"]:
        if source == "vendor":
            path = _vendor_icon(technology)
        elif source == "bundled":
            path = _svg_asset(BUNDLED, ICONS["bundled"]["technologies"].get(technology))
            path = path or _svg_asset(BUNDLED, bundled_fallback)
        elif source == "custom":
            path = _svg_asset(user_icon_directory(), ICONS["custom"].get(technology))
        elif source == "extension":
            path = _extension_icon(technology)
        else:
            raise ValueError(f"Unknown icon source in icons.json: {source}")
        if path:
            return path
    return None


def data_uri(path: Path) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _extract_svg(archive: bytes, target: Path) -> int:
    saved = 0
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        for entry in bundle.infolist():
            path = PurePosixPath(entry.filename)
            unsafe = path.is_absolute() or ".." in path.parts
            if entry.is_dir() or path.suffix.lower() != ".svg" or "__MACOSX" in path.parts or unsafe:
                continue
            destination = target.joinpath(*path.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(bundle.read(entry))
            saved += 1
    return saved
