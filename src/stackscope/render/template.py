"""Build the browser preview from templates/ and static/."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from string import Template

from ..config import STYLE


PACKAGE = Path(__file__).resolve().parents[1]
_TOKEN = re.compile(r"__([a-z_]+)__")


@lru_cache(maxsize=None)
def _fragment(name: str) -> Template:
    return Template((PACKAGE / "templates" / name).read_text(encoding="utf-8").strip())


def fill_fragment(name: str, /, **values: object) -> str:
    return _fragment(name).substitute({key: escape(str(value)) for key, value in values.items()})


def script_json(value: object) -> str:
    """JSON that is safe inside a script element: project data cannot close the element."""
    return json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def fill_preview(values: dict[str, str]) -> str:
    values = {**values, "style_config": script_json(STYLE)}
    template = (PACKAGE / "templates/preview.html").read_text(encoding="utf-8")
    template = template.replace("__style__", (PACKAGE / "static/css/preview.css").read_text(encoding="utf-8"))
    template = template.replace("__script__", (PACKAGE / "static/js/preview.js").read_text(encoding="utf-8"))
    # One pass, so text inside the inserted data is never treated as a token.
    return _TOKEN.sub(lambda match: str(values[match[1]]) if match[1] in values else match[0], template)
