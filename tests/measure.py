"""How much of what a scan draws is right, and how much of what is there it finds.

    python3 -B tests/measure.py tests/truth/mini-redis.json /path/to/mini-redis

The truth file was written by hand from the project's sources. Two things are measured: the lines between
components and topics, and the references between files. It is not a test: it prints, it does not fail.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stackscope.model.vocabulary import KEY, LINK, NODE  # noqa: E402
from stackscope.scan import scan_path  # noqa: E402
from stackscope.scan.model_store import graph_from  # noqa: E402


def names(blueprint, graph, components: set[str]) -> dict[str, str]:
    """Node id -> the name the truth uses, for the nodes that stand for a component or a topic."""
    found = {}
    for identity, node in graph.nodes.items():
        if node.kind == NODE.topic:
            found[identity] = f"{KEY.topic}:{node.name}"
        for name in (node.name, *node.containers, blueprint.components[identity].name):
            if name in components and not identity.startswith(f"{KEY.file}:"):
                found.setdefault(identity, name)
    return found


def show(title: str, drawn: set, true: set) -> None:
    right = drawn & true
    precision = f"{len(right) / len(drawn):.2f}" if drawn else "-"
    recall = f"{len(right) / len(true):.2f}" if true else "-"
    print(f"{title}: drawn {len(drawn)}, true {len(true)}, right {len(right)}, precision {precision}, recall {recall}")
    for label, items in (("wrong", drawn - true), ("missing", true - drawn)):
        for source, target in sorted(items):
            print(f"  {label}: {source} -> {target}")


def measure(truth_file: str, project: str) -> None:
    truth = json.loads(Path(truth_file).read_text(encoding="utf-8"))
    blueprint = scan_path(project)
    graph = graph_from(blueprint)
    known = names(blueprint, graph, set(truth["components"]))
    solid, order = set(), set()
    proof: dict[tuple[str, str], set[str]] = {}
    for (source, target, kind), evidence in graph.links.items():
        pair = (known.get(source, graph.nodes[source].name), known.get(target, graph.nodes[target].name))
        (order if kind == LINK.starts_after else solid).add(pair)
        if kind != LINK.starts_after:
            proof.setdefault(pair, set()).update(item.split(" ")[0] for item in evidence)
    if truth["components"]:
        connections = {(item["from"], item["to"]) for item in truth["connections"]}
        ordered = {(item["from"], item["to"]) for item in truth.get("start_order", [])}
        show("connections", solid, connections)
        show("start order only", order, ordered)
        proven = {(item["from"], item["to"]) for item in truth["connections"]
                  if item["source"] in proof.get((item["from"], item["to"]), set())}
        print(f"drawn from the true line: {len(proven)} of {len(solid & connections)} right connections")
        for pair in sorted((solid & connections) - proven):
            print(f"  other line: {pair[0]} -> {pair[1]} {sorted(proof[pair])}")
    references = {(item["from"], item["to"]) for item in truth.get("file_references", [])}
    covered = {name for pair in references for name in pair}
    left_out = ("test", "example")
    drawn = {(source, target) for source, target, _, _ in graph.references
             if (source in covered or not truth["components"]) and not any(word in source for word in left_out)}
    show("file references", drawn, references)


if __name__ == "__main__":
    measure(sys.argv[1], sys.argv[2])
