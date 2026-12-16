"""The grid layout: where each box stands, and that no line crosses a box. Used by the map and the System view."""

from __future__ import annotations

import random
import unittest

from support import ROOT  # noqa: F401  puts src on the import path

from stackscope.config import DIAGRAM
from stackscope.render.layout import place_grid
from stackscope.render.map_data import VIEW

MAP_SIZE = VIEW["layout"]
SYSTEM_SIZE = DIAGRAM["system_view"]["layout"]


def rectangle(placement, key, size):
    x, y = placement.positions[key]
    return x, y, size["card_width"], size["card_height"]


def crossings(placement, edges, size, bus=None) -> list[str]:
    """Lines that pass through the inside of a box that is not one of their ends."""
    found = []
    for source, target in edges:
        points = placement.routes[(source, target)]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            for key in placement.positions:
                if key in (source, target):
                    continue
                x, y, width, height = rectangle(placement, key, size)
                if key == bus:
                    width, height = placement.width, size["bus_height"]
                if min(x1, x2) < x + width - 1 and max(x1, x2) > x + 1 and min(y1, y2) < y + height - 1 and max(y1, y2) > y + 1:
                    found.append(f"{source}->{target} crosses {key}")
    return found


def random_graph(seed: int, count: int, links: int):
    generator = random.Random(seed)
    nodes = [f"n{number}" for number in range(count)]
    edges = set()
    links = min(links, count * (count - 1))
    while len(edges) < links:
        a, b = generator.sample(nodes, 2)
        edges.add((a, b))
    return nodes, sorted(edges)


class Rows(unittest.TestCase):
    def test_a_target_is_in_a_row_below_its_source(self) -> None:
        placement = place_grid(["a", "b", "c"], [("a", "b"), ("b", "c")], set(), MAP_SIZE)
        ys = [placement.positions[key][1] for key in "abc"]
        self.assertEqual(ys, sorted(ys))
        self.assertEqual(len(set(ys)), 3)
        self.assertEqual(placement.rows, 3)

    def test_unconnected_boxes_in_last_go_to_the_bottom(self) -> None:
        placement = place_grid(["a", "b", "alone"], [("a", "b")], {"alone"}, MAP_SIZE)
        self.assertGreater(placement.positions["alone"][1], placement.positions["b"][1] - 1)

    def test_below_stays_under_everything_else(self) -> None:
        placement = place_grid(["a", "b", "out"], [("a", "b"), ("a", "out")], set(), MAP_SIZE, below={"out"})
        self.assertGreater(placement.positions["out"][1], placement.positions["b"][1])

    def test_first_leads_its_row(self) -> None:
        placement = place_grid(["a", "b", "c"], [], set(), SYSTEM_SIZE, first={"c"})
        self.assertEqual(min(placement.positions, key=lambda key: placement.positions[key][0]), "c")

    def test_a_wide_row_wraps_at_the_most_columns(self) -> None:
        nodes = [f"n{number}" for number in range(MAP_SIZE["max_columns"] + 2)]
        placement = place_grid(nodes, [], set(), MAP_SIZE)
        self.assertEqual(placement.rows, 2)

    def test_a_cycle_is_laid_out(self) -> None:
        placement = place_grid(["a", "b"], [("a", "b"), ("b", "a")], set(), MAP_SIZE)
        self.assertEqual(set(placement.routes), {("a", "b"), ("b", "a")})

    def test_nothing_gives_an_empty_placement(self) -> None:
        placement = place_grid([], [], set(), MAP_SIZE)
        self.assertEqual((placement.positions, placement.routes, placement.rows), ({}, {}, 0))

    def test_the_same_input_gives_the_same_placement(self) -> None:
        nodes, edges = random_graph(3, 12, 18)
        first = place_grid(nodes, edges, set(), MAP_SIZE)
        second = place_grid(nodes, edges, set(), MAP_SIZE)
        self.assertEqual((first.positions, first.routes), (second.positions, second.routes))


class Lines(unittest.TestCase):
    def test_a_line_starts_at_its_source_and_ends_at_its_target(self) -> None:
        placement = place_grid(["a", "b"], [("a", "b")], set(), MAP_SIZE)
        points = placement.routes[("a", "b")]
        ax, ay, width, height = rectangle(placement, "a", MAP_SIZE)
        bx, by, _, _ = rectangle(placement, "b", MAP_SIZE)
        self.assertEqual(points[0][1], ay + height)
        self.assertTrue(ax <= points[0][0] <= ax + width)
        self.assertEqual(points[-1][1], by)
        self.assertTrue(bx <= points[-1][0] <= bx + width)

    def test_a_line_that_goes_up_is_the_same_line_in_the_other_direction(self) -> None:
        down = place_grid(["a", "b"], [("a", "b")], set(), MAP_SIZE).routes[("a", "b")]
        up = place_grid(["a", "b"], [("a", "b"), ("b", "a")], set(), MAP_SIZE).routes[("b", "a")]
        self.assertEqual(sorted(down), sorted(up))

    def test_lines_are_straight_up_and_down_or_sideways(self) -> None:
        nodes, edges = random_graph(5, 10, 16)
        placement = place_grid(nodes, edges, set(), MAP_SIZE)
        for points in placement.routes.values():
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                self.assertTrue(x1 == x2 or y1 == y2, points)

    def test_no_point_is_repeated(self) -> None:
        nodes, edges = random_graph(7, 10, 16)
        placement = place_grid(nodes, edges, set(), SYSTEM_SIZE)
        for points in placement.routes.values():
            self.assertTrue(all(a != b for a, b in zip(points, points[1:])), points)

    def test_no_line_crosses_a_box_in_many_random_graphs(self) -> None:
        for seed in range(40):
            nodes, edges = random_graph(seed, 4 + seed % 12, 3 + seed % 20)
            for size in (MAP_SIZE, SYSTEM_SIZE):
                with self.subTest(seed=seed, size=size["card_width"]):
                    placement = place_grid(nodes, edges, set(), size)
                    self.assertEqual(crossings(placement, edges, size), [])

    def test_boxes_do_not_overlap(self) -> None:
        nodes, edges = random_graph(11, 14, 20)
        placement = place_grid(nodes, edges, set(), MAP_SIZE)
        boxes = [rectangle(placement, key, MAP_SIZE) for key in nodes]
        for number, (x, y, width, height) in enumerate(boxes):
            for ox, oy, _, _ in boxes[number + 1:]:
                self.assertFalse(x < ox + width and ox < x + width and y < oy + height and oy < y + height)

    def test_the_drawing_is_as_wide_and_high_as_what_it_holds(self) -> None:
        nodes, edges = random_graph(13, 9, 14)
        placement = place_grid(nodes, edges, set(), MAP_SIZE)
        for points in placement.routes.values():
            self.assertTrue(all(0 <= x <= placement.width and 0 <= y <= placement.height for x, y in points))
        for key in nodes:
            x, y, width, height = rectangle(placement, key, MAP_SIZE)
            self.assertLessEqual(x + width, placement.width + 1)
            self.assertLessEqual(y + height, placement.height + 1)


class Bus(unittest.TestCase):
    NODES = ["a", "b", "c", "d", "db", "bus"]
    EDGES = [("a", "bus"), ("b", "bus"), ("c", "bus"), ("a", "db"), ("d", "bus")]

    def placed(self):
        return place_grid(self.NODES, self.EDGES, {"db"}, SYSTEM_SIZE, bus="bus")

    def test_the_bus_is_under_every_other_box(self) -> None:
        placement = self.placed()
        bus_y = placement.positions["bus"][1]
        for key in self.NODES[:-1]:
            self.assertLess(placement.positions[key][1] + SYSTEM_SIZE["card_height"], bus_y)

    def test_the_bus_is_as_wide_as_the_drawing_and_has_its_own_height(self) -> None:
        placement = self.placed()
        self.assertEqual(placement.positions["bus"][0], 0)
        self.assertEqual(placement.height, placement.positions["bus"][1] + SYSTEM_SIZE["bus_height"])
        for key in self.NODES[:-1]:
            self.assertLessEqual(placement.positions[key][0] + SYSTEM_SIZE["card_width"], placement.width + 1)

    def test_every_line_into_the_bus_ends_straight_above_it(self) -> None:
        placement = self.placed()
        bus_y = placement.positions["bus"][1]
        for edge in self.EDGES:
            if "bus" in edge:
                points = placement.routes[edge]
                self.assertEqual(points[-1][1], bus_y)
                self.assertEqual(points[-2][0], points[-1][0])

    def test_each_client_has_a_track_of_its_own(self) -> None:
        placement = self.placed()
        ends = [placement.routes[edge][-1][0] for edge in self.EDGES if "bus" in edge]
        self.assertEqual(len(ends), len(set(ends)))

    def test_no_line_crosses_a_box(self) -> None:
        placement = self.placed()
        self.assertEqual(crossings(placement, self.EDGES, SYSTEM_SIZE, bus="bus"), [])

    def test_the_bus_does_not_decide_the_rows(self) -> None:
        with_bus = place_grid(self.NODES, self.EDGES, {"db"}, SYSTEM_SIZE, bus="bus")
        without = place_grid([key for key in self.NODES if key != "bus"], [e for e in self.EDGES if "bus" not in e],
                             {"db"}, SYSTEM_SIZE)
        self.assertEqual(with_bus.rows, without.rows)

    def test_many_random_graphs_with_a_bus_have_no_crossings(self) -> None:
        for seed in range(30):
            nodes, edges = random_graph(seed, 5 + seed % 8, 4 + seed % 12)
            edges = [edge for edge in edges if edge[0] != edge[1]]
            clients = [(key, "bus") for key in nodes[: 2 + seed % 4] if (key, "bus") not in edges]
            with self.subTest(seed=seed):
                placement = place_grid([*nodes, "bus"], edges + clients, set(), SYSTEM_SIZE, bus="bus")
                self.assertEqual(crossings(placement, edges + clients, SYSTEM_SIZE, bus="bus"), [])


if __name__ == "__main__":
    unittest.main()
