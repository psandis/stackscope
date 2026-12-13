"""In every picture of every case: no line or label covers a box, and every component is named."""

from __future__ import annotations

import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from support import cases, prepared

from stackscope.icons import BUNDLED, data_uri
from stackscope.model import Component
from stackscope.render import render_flow, render_html, render_svg, render_system
from stackscope.render.flow import build_flow
from stackscope.render.style import icon_data_uri
from stackscope.render.system import build_system
from stackscope.scan import scan_path


def overlap(a, b) -> bool:
    return a.x < b.x + b.width and a.x + a.width > b.x and a.y < b.y + b.height and a.y + a.height > b.y


def crossings(routes, boxes) -> list[str]:
    problems = []
    for link, points in routes:
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            problems += [
                f"{link.source} -> {link.target} crosses {box.id}" for box in boxes
                if min(x1, x2) < box.x + box.width - 1 and max(x1, x2) > box.x + 1
                and min(y1, y2) < box.y + box.height - 1 and max(y1, y2) > box.y + 1
            ]
    return problems


def buildable(build):
    """The drawing of each case that this view can show; others are skipped by the view itself."""
    for name, case in cases():
        if "error" in case:
            continue
        with prepared(case) as project:
            blueprint = scan_path(project)
        try:
            drawing = build(blueprint)
        except ValueError:
            continue
        yield name, blueprint, drawing


class SystemView(unittest.TestCase):
    def test_nothing_covers_a_box(self) -> None:
        drawn = 0
        for name, _, drawing in buildable(build_system):
            drawn += 1
            with self.subTest(case=name):
                cards = list(drawing.cards.values())
                self.assertEqual(crossings(drawing.routes, cards), [])
                for index, label in enumerate(drawing.labels):
                    for other in [*cards, *drawing.labels[index + 1 :]]:
                        self.assertFalse(overlap(label, other), f"label '{label.verb}' covers something")
        self.assertGreater(drawn, 3)

    def test_every_box_is_named_in_the_picture(self) -> None:
        for name, blueprint, drawing in buildable(build_system):
            with self.subTest(case=name):
                picture = render_system(blueprint)
                for card in drawing.cards.values():
                    self.assertIn(card.name[:20], picture)


class FlowView(unittest.TestCase):
    def test_nothing_covers_a_box(self) -> None:
        drawn = 0
        for name, _, flow in buildable(build_flow):
            drawn += 1
            with self.subTest(case=name):
                self.assertEqual(crossings(flow.routes, list(flow.cards.values())), [])
        self.assertGreater(drawn, 0)

    def test_steps_are_numbered_without_gaps(self) -> None:
        for name, _, flow in buildable(build_flow):
            with self.subTest(case=name):
                steps = sorted(int(edge.step) for edge, _ in flow.routes if edge.style == "main")
                self.assertEqual(steps, list(range(1, len(steps) + 1)))


class SharedRendering(unittest.TestCase):
    def test_drawings_are_valid_svg(self) -> None:
        for build, render in ((build_system, render_system), (build_flow, render_flow)):
            for name, blueprint, _ in buildable(build):
                with self.subTest(format=render.__name__, case=name):
                    self.assertTrue(ElementTree.fromstring(render(blueprint)).tag.endswith("}svg"))
        for name, case in cases():
            if "error" in case:
                continue
            with self.subTest(case=name), prepared(case) as project:
                blueprint = scan_path(project)
                self.assertTrue(ElementTree.fromstring(render_svg(blueprint)).tag.endswith("}svg"))

    def test_official_vendor_icon_then_custom_fallback(self) -> None:
        component = Component(id="bucket", name="bucket", type="storage", technology="aws_s3_bucket")
        vendor = BUNDLED / "aws/s3.svg"
        custom = BUNDLED / "brands/terraform.svg"
        with patch("stackscope.icons._vendor_icon", return_value=vendor):
            self.assertEqual(icon_data_uri(component), data_uri(vendor))
        with patch("stackscope.icons._vendor_icon", return_value=None):
            self.assertEqual(icon_data_uri(component), data_uri(vendor))
        with patch("stackscope.icons.user_icon_directory", return_value=BUNDLED):
            with patch.dict("stackscope.icons.ICONS", {"custom": {"acme_queue": "brands/terraform.svg"}}):
                with prepared({"project": "examples/event-flow"}) as project:
                    blueprint = scan_path(project)
                blueprint.components["event_ingest"].technology = "acme_queue"
                for render in (render_svg, render_html, render_system, render_flow):
                    with self.subTest(format=render.__name__):
                        self.assertIn(data_uri(custom), render(blueprint))


if __name__ == "__main__":
    unittest.main()
