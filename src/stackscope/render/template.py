"""Build the browser preview from templates/ and static/."""

from __future__ import annotations

import re
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1]
_TOKEN = re.compile(r"__([a-z_]+)__")


def fill_preview(values: dict[str, str]) -> str:
    template = (PACKAGE / "templates/preview.html").read_text(encoding="utf-8")
    template = template.replace("__style__", (PACKAGE / "static/css/preview.css").read_text(encoding="utf-8"))
    template = template.replace("__script__", (PACKAGE / "static/js/preview.js").read_text(encoding="utf-8"))
    # One pass, so text inside the inserted data is never treated as a token.
    return _TOKEN.sub(lambda match: str(values[match[1]]) if match[1] in values else match[0], template)
