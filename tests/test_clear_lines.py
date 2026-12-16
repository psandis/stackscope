"""No line of any view goes through a box."""

from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.config import STYLE
from stackscope.model import Blueprint, Component, Relationship
from stackscope.render.flow import build_flow
from stackscope.render.map_data import VIEW, Box, Curve
from stackscope.render.map_layout import _along, around_broker
from stackscope.render.map_view import build_map
from stackscope.render.routing import keep_clear
from stackscope.render.system import build_system
from stackscope.scan import scan_path

LINES = STYLE["routing"]
CARD = (VIEW["layout"]["card_width"], VIEW["layout"]["card_height"])


def box(x, y, width=100, height=60):
    return {"x": x, "y": y, "width": width, "height": height}


def through(points, boxes) -> list[str]:
    """The boxes that a line passes through the inside of."""
    found = []
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        found += [key for key, item in boxes.items()
                  if min(x1, x2) < item["x"] + item["width"] - 1 and max(x1, x2) > item["x"] + 1
                  and min(y1, y2) < item["y"] + item["height"] - 1 and max(y1, y2) > item["y"] + 1]
    return found


def map_crossings(drawing) -> list[str]:
    boxes = {key: box(item.x, item.y, *CARD) for key, item in drawing.boxes.items() if not item.hidden}
    return [f"{source}->{target} {hit}" for source, target, points, _, _ in drawing.routes
            for hit in through(_along(points) if isinstance(points, Curve) else points, boxes)]


def card_crossings(cards, routes, ends) -> list[str]:
    boxes = {key: box(item.x, item.y, item.width, item.height) for key, item in cards.items()}
    return [f"{ends(line)} {hit}" for line, points in routes for hit in through(points, boxes)]


class TheRouter(unittest.TestCase):
    def test_a_line_that_goes_through_nothing_is_left_as_it_is(self) -> None:
        boxes = {"a": box(0, 0), "b": box(300, 0)}
        line = [(100, 30), (300, 30)]
        self.assertIs(keep_clear(line, boxes, LINES), line)

    def test_a_line_through_a_box_goes_around_it_between_the_same_ends(self) -> None:
        boxes = {"a": box(0, 0), "middle": box(200, 0), "b": box(400, 0)}
        line = keep_clear([(100, 30), (400, 30)], boxes, LINES)
        self.assertEqual((line[0], line[-1]), ((100, 30), (400, 30)))
        self.assertEqual(through(line, boxes), [])
        self.assertTrue(all(a[0] == b[0] or a[1] == b[1] for a, b in zip(line, line[1:])), line)

    def test_it_leaves_and_arrives_on_the_sides_the_line_had(self) -> None:
        boxes = {"a": box(0, 0), "middle": box(0, 120), "b": box(0, 240)}
        line = keep_clear([(50, 60), (50, 240)], boxes, LINES)
        self.assertEqual(through(line, boxes), [])
        self.assertEqual(line[1][0], 50)
        self.assertGreater(line[1][1], 60)
        self.assertEqual(line[-2][0], 50)
        self.assertLess(line[-2][1], 240)

    def test_a_line_into_the_right_side_of_a_box_arrives_from_the_right(self) -> None:
        boxes = {"a": box(400, 0), "middle": box(200, 0), "b": box(0, 0)}
        line = keep_clear([(400, 30), (100, 30)], boxes, LINES)
        self.assertEqual(through(line, boxes), [])
        self.assertGreater(line[-2][0], 100)


class TheViews(unittest.TestCase):
    def test_a_line_from_one_side_of_a_broker_to_the_other_passes_no_topic(self) -> None:
        boxes = {key: Box(key, "", "", "folder") for key in ("writer", "reader", "one", "two", "three", "broker")}
        links = {("writer", "one", "publishes"): ["a:1"], ("writer", "two", "publishes"): ["a:2"],
                 ("writer", "three", "publishes"): ["a:3"], ("one", "reader", "consumes"): ["b:1"],
                 ("writer", "reader", "imports"): ["a:4"]}
        drawing = around_broker(boxes, links, ["one", "two", "three"], ["broker"])
        self.assertEqual(map_crossings(drawing), [])
        self.assertEqual(len(drawing.routes), 5)

    def test_a_system_with_many_external_services_has_no_line_through_a_card(self) -> None:
        blueprint = Blueprint(name="many", root_path="/many")
        blueprint.add_component(Component(id="app", name="app", type="application"))
        for number in range(24):
            key = f"api{number:02}"
            blueprint.add_component(Component(id=key, name=key, type="integration"))
            blueprint.add_relationship(Relationship(source="app", target=key, type="uses"))
        drawing = build_system(blueprint)
        self.assertEqual(card_crossings(drawing.cards, drawing.routes, lambda link: f"{link.source}->{link.target}"), [])

    def test_no_view_of_any_case_has_a_line_through_a_box(self) -> None:
        for name, case in cases():
            if "error" in case:
                continue
            with prepared(case) as project:
                blueprint = scan_path(project)
            with self.subTest(case=name, view="map"):
                drawing = build_map(blueprint)
                for view in (drawing, *drawing.views.values()):
                    self.assertEqual(map_crossings(view), [])
            for label, build, ends in (("system", build_system, lambda line: f"{line.source}->{line.target}"),
                                       ("flow", build_flow, lambda line: f"{line.source}->{line.target}")):
                try:
                    drawing = build(blueprint)
                except ValueError:
                    continue
                with self.subTest(case=name, view=label):
                    self.assertEqual(card_crossings(drawing.cards, drawing.routes, ends), [])


if __name__ == "__main__":
    unittest.main()
