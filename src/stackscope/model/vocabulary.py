"""The names of the kinds of things, links, files, tags and keys, from config/graph.json.

Code asks for a name here and never writes one. The blueprint model is described in
docs/blueprint-model.md.
"""

from __future__ import annotations

from types import SimpleNamespace

from ..config.loader import _load


_VOCABULARY = _load("graph.json")["vocabulary"]
NODE = SimpleNamespace(**_VOCABULARY["nodes"])
LINK = SimpleNamespace(**_VOCABULARY["links"])
FILE = SimpleNamespace(**_VOCABULARY["files"])
COMPONENT = SimpleNamespace(**_VOCABULARY["components"])
KEY = SimpleNamespace(**_VOCABULARY["keys"])
ID = SimpleNamespace(**_VOCABULARY["ids"])
CONFIDENCE = SimpleNamespace(**_VOCABULARY["confidence"])
EVIDENCE = SimpleNamespace(**_VOCABULARY["evidence"])
TAG = SimpleNamespace(**_VOCABULARY["tags"])
META = SimpleNamespace(**_VOCABULARY["metadata"])
NAME = SimpleNamespace(**_VOCABULARY["names"])
