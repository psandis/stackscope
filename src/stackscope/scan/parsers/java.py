"""Kafka producers and consumers in Java code. Only records what is written; enrich resolves it."""

from __future__ import annotations

import re

from ...config import CONFIG
from ...model import Blueprint
from ...utils import line_of


def scan_java(blueprint: Blueprint, source_path: str, text: str) -> None:
    rules = CONFIG["java_kafka"]
    code = _without_comments(text)
    for pattern in rules["constants"]:
        for match in re.finditer(pattern, code):
            found = match.groupdict()
            blueprint.add_evidence("java_constant", source_path, {key: value for key, value in found.items() if value})

    stack = CONFIG["java_stack"]
    for framework, pattern in stack["frameworks"].items():
        if re.search(pattern, code):
            blueprint.add_evidence("java_stack", source_path, {"framework": framework})
    for match in re.finditer(stack["api"], code):
        blueprint.add_evidence("java_stack", source_path, {"api": match.group(1)})

    if "kafka" not in code.lower() and "KStream" not in code:
        return
    for direction in ("publishes", "consumes"):
        for rule in rules[direction]:
            if rule.get("only_with", "") not in code:
                continue
            for match in re.finditer(rule["pattern"], code, flags=re.DOTALL):
                blueprint.add_evidence(
                    "java_kafka",
                    source_path,
                    {
                        "direction": direction,
                        "expression": match.group(1).strip(),
                        "is_pattern": rule.get("is_pattern", False),
                        "line": line_of(code, match.start()),
                    },
                )


def _without_comments(text: str) -> str:
    """Blank out comments but keep line numbers."""
    pattern = r'("(?:\\.|[^"\\\n])*")|/\*.*?\*/|//[^\n]*'
    return re.sub(pattern, lambda m: m.group(1) or "\n" * m.group(0).count("\n"), text, flags=re.DOTALL)
