"""Replace §name§ in drawn output with the colour of that name from the configuration."""

from __future__ import annotations

import re


_TOKEN = re.compile(r"§([a-z_]+)§")


def paint(text: str, colours: dict) -> str:
    return _TOKEN.sub(lambda match: colours[match[1]], text)
