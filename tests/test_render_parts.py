"""The parts of the views, each on its own: the System view, the Flow view, and the three parts of the project map
(what is on it, where it stands, how it is drawn)."""

from __future__ import annotations

import unittest
import xml.dom.minidom

from support import cases, prepared

from stackscope.model.summary import summarised
from stackscope.render.flow import FLOW, _gather, build_flow
from stackscope.render.map_data import FRAME, VIEW, Box
from stackscope.render.map_layout import around_broker, layered
from stackscope.render.map_svg import _clip, render_map
from stackscope.render.map_view import build_map
from stackscope.render.system import ROLE, Card, Link, _clouds, _labels, _routes_to_outside, build_system
from stackscope.scan import scan_path

KEPT: dict[str, object] = {}


def blueprint_of(name: str):
    if name not in KEPT:
        with prepared(dict(cases())[name]) as project:
            KEPT[name] = scan_path(project)
    return KEPT[name]


class SystemParts(unittest.TestCase):
    def test_the_actor_is_drawn_above_the_entry_it_calls(self) -> None:
        drawing = build_system(blueprint_of("sample_app"))
        actor, entry = drawing.cards[ROLE.actor], drawing.cards["nginx_gateway"]
        self.assertEqual(actor.x, entry.x)
        self.assertLess(actor.y + actor.height, entry.y)
        link, points = next((link, points) for link, points in drawing.routes if link.source == ROLE.actor)
        self.assertEqual((points[0][0], points[-1][0]), (entry.x + entry.width / 2,) * 2)
        self.assertEqual(points[-1][1], entry.y)
        self.assertTrue(link.inferred)

    def test_an_external_service_stands_at_the_side_and_its_line_leaves_the_system_on_the_right(self) -> None:
        drawing = build_system(blueprint_of("sample_app"))
        stripe = drawing.cards["stripe"]
        x, y, width, height = drawing.system
        self.assertGreaterEqual(stripe.x, x + width)
        link, points = next((link, points) for link, points in drawing.routes if link.target == "stripe")
        self.assertEqual(points[-1], (stripe.x, stripe.y + stripe.height / 2))
        self.assertTrue(any(px >= x + width for px, _ in points))

    def test_each_external_line_has_its_own_lane(self) -> None:
        cards = {key: Card(key, "application", key, key, "", "", "") for key in ("a", "b")}
        cards.update({key: Card(key, ROLE.outside, key, key, "", "", "") for key in ("x", "y")})
        for number, card in enumerate(cards.values()):
            card.x, card.y, card.width, card.height = number * 10, number * 400, 320, 168
        links = [Link("a", "x", "calls", "", False), Link("b", "y", "calls", "", False)]
        routes = _routes_to_outside(links, cards, [cards["a"], cards["b"]], {"a", "b"}, 1000)
        turns = [max(px for px, _ in points) for _, points in routes]
        self.assertEqual(len(set(turns)), 2)
        self.assertTrue(all(turn > 1000 for turn in turns))

    def test_a_line_into_the_bus_has_no_label_and_other_lines_name_every_verb_once(self) -> None:
        drawing = build_system(blueprint_of("busy_broker"))
        bus = next(card for card in drawing.cards.values() if card.bus)
        self.assertEqual(bus.title.lower(), "message broker")
        self.assertEqual(len(drawing.labels), 2)
        pipeline = build_system(blueprint_of("pipeline"))
        self.assertIn("proxies requests to / calls", {label.verb for label in pipeline.labels})

    def test_labels_of_one_target_are_one_label(self) -> None:
        cards = {"t": Card("t", "application", "t", "t", "", "", "")}
        cards["t"].x, cards["t"].y = 100, 500
        links = [Link("a", "t", "calls", ":80", False), Link("b", "t", "calls", ":80", False), Link("c", "t", "uses", "", False)]
        routes = [(link, [(0, 0), (130, 400)]) for link in links]
        labels = _labels(routes, cards, 100)
        self.assertEqual([(label.verb, label.detail) for label in labels], [("calls / uses", ":80")])

    def test_the_clouds_stand_one_under_the_other_below_the_external_services(self) -> None:
        drawing = build_system(blueprint_of("sample_app"))
        self.assertEqual([cloud.name for cloud, _, _ in drawing.clouds], ["AWS"])
        _, resources, (x, y, width, height) = drawing.clouds[0]
        self.assertEqual(len(resources), 2)
        self.assertGreaterEqual(y, drawing.cards["stripe"].y + drawing.cards["stripe"].height)
        self.assertEqual(_clouds([], [], 10, 20), [])

    def test_one_picture_holds_everything_it_draws(self) -> None:
        for name in ("sample_app", "busy_broker", "pipeline", "calls"):
            with self.subTest(name=name):
                drawing = build_system(blueprint_of(name))
                for card in drawing.cards.values():
                    self.assertLessEqual(card.x + card.width, drawing.width)
                    self.assertLessEqual(card.y + card.height, drawing.height)
                for _, points in drawing.routes:
                    self.assertTrue(all(0 <= x <= drawing.width and 0 <= y <= drawing.height for x, y in points))

    def test_more_than_one_project_is_not_one_system(self) -> None:
        blueprint = blueprint_of("sample_app")
        copy = summarised(blueprint)
        first = next(iter(copy.components.values()))
        original = dict(first.metadata)
        try:
            first.metadata["project"] = "one"
            next(item for item in list(copy.components.values())[1:]).metadata["project"] = "two"
            with self.assertRaises(ValueError):
                build_system(copy)
        finally:
            first.metadata.clear()
            first.metadata.update(original)


class FlowParts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blueprint = summarised(blueprint_of("event_flow"))

    def test_the_services_that_move_events_the_sink_and_the_failure_topic_are_found(self) -> None:
        movers, sinks, nodes, links, failures = _gather(self.blueprint)
        self.assertEqual(sorted(movers), ["event_engine", "event_ingest"])
        self.assertEqual(sinks, ["event_store"])
        self.assertEqual(failures, {"topic_events_failed": "event_engine"})
        self.assertEqual(nodes["topic_events_failed"].kind, FLOW.failure)
        self.assertEqual(nodes["external_Producer"].kind, FLOW.external)

    def test_each_link_has_two_ends_that_are_boxes_and_a_confidence(self) -> None:
        _, _, nodes, links, _ = _gather(self.blueprint)
        self.assertTrue(links)
        for source, target, label, confidence in links:
            self.assertIn(source, nodes)
            self.assertIn(target, nodes)
            self.assertTrue(label or confidence == "declared")
            self.assertIn(confidence, ("found", "declared", "inferred"))

    def test_a_topic_nobody_reads_gets_a_reader_outside(self) -> None:
        _, _, nodes, links, _ = _gather(self.blueprint)
        reader = next(key for key in nodes if key.startswith(FLOW.reader_id))
        self.assertEqual(nodes[reader].kind, FLOW.external)
        self.assertTrue(any(target == reader and confidence == "inferred" for _, target, _, confidence in links))

    def test_the_flow_stands_in_columns_that_follow_the_order_of_the_events(self) -> None:
        flow = build_flow(self.blueprint)
        order = ["external_Producer", "event_ingest", "topic_events_raw", "event_engine"]
        xs = [flow.cards[key].x for key in order]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(len(set(xs)), 4)

    def test_the_failure_topic_is_below_the_service_that_publishes_it(self) -> None:
        flow = build_flow(self.blueprint)
        failure, engine = flow.cards["topic_events_failed"], flow.cards["event_engine"]
        self.assertGreater(failure.y, engine.y + engine.height)
        self.assertAlmostEqual(failure.centre, engine.centre)

    def test_the_zones_follow_each_other_and_hold_their_boxes(self) -> None:
        flow = build_flow(self.blueprint)
        tops = [(label, top, height) for label, _, top, height in flow.zones]
        self.assertGreaterEqual(len(tops), 2)
        ends = [top + height for _, top, height in tops]
        self.assertEqual(sorted(ends), ends)
        store = flow.cards["event_store"]
        _, storage_top, storage_height = tops[-1]
        self.assertTrue(storage_top <= store.y <= storage_top + storage_height)
        self.assertLessEqual(max(node.y + node.height for node in flow.cards.values()), flow.height)

    def test_every_numbered_step_is_once(self) -> None:
        flow = build_flow(self.blueprint)
        steps = [edge.step for edge, _ in flow.routes if edge.style == FLOW.main]
        self.assertEqual(steps, [str(number) for number in range(1, len(steps) + 1)])

    def test_without_a_broker_there_is_no_flow(self) -> None:
        with self.assertRaises(ValueError):
            build_flow(blueprint_of("calls"))


class MapLayout(unittest.TestCase):
    def boxes(self, *keys: str, external: tuple[str, ...] = ()) -> dict[str, Box]:
        return {key: Box(key, "", "", "folder", external=key in external) for key in keys}

    def test_the_projects_own_things_are_in_its_frame_and_outside_things_below_it(self) -> None:
        boxes = self.boxes("a", "b", "db", external=("db",))
        drawing = layered("shop", boxes, {("a", "b", "imports"): ["x:1"], ("b", "db", "uses"): ["y:2"]})
        kind, title, x, y, width, height = drawing.frames[0]
        self.assertEqual((kind, title), (FRAME["project"], "shop"))
        for key in ("a", "b"):
            self.assertTrue(y <= boxes[key].y and boxes[key].y + VIEW["layout"]["card_height"] <= y + height)
        self.assertGreaterEqual(boxes["db"].y, y + height)

    def test_a_line_in_both_directions_is_one_line_with_an_arrow_at_both_ends(self) -> None:
        drawing = layered("p", self.boxes("a", "b"), {("a", "b", "imports"): ["x:1"], ("b", "a", "imports"): ["y:2"]})
        self.assertEqual(len(drawing.routes), 1)
        self.assertEqual(drawing.routes[0][4], VIEW["styles"]["both"])
        self.assertEqual(sorted(drawing.routes[0][3]), ["x:1", "y:2"])

    def test_a_start_order_alone_is_drawn_dashed(self) -> None:
        drawing = layered("p", self.boxes("a", "b"), {("a", "b", "starts_after"): ["x:1"]})
        self.assertEqual(drawing.routes[0][4], "starts_after")

    def test_nothing_of_its_own_means_no_frame(self) -> None:
        drawing = layered("p", self.boxes("x", external=("x",)), {})
        self.assertEqual(drawing.frames, [])

    def test_the_line_of_the_whole_project_starts_at_the_edge_of_its_frame(self) -> None:
        boxes = self.boxes("whole", "a", "db", external=("db",))
        boxes["whole"].hidden = True
        drawing = layered("p", boxes, {("whole", "db", "uses"): ["x:1"], ("a", "db", "uses"): ["y:1"]})
        bottom = drawing.frames[0][3] + drawing.frames[0][5]
        points = next(points for source, _, points, _, _ in drawing.routes if source == "whole")
        self.assertEqual(points[0][1], bottom)

    def test_a_broker_is_the_middle_with_writers_on_one_side_and_readers_on_the_other(self) -> None:
        blueprint = blueprint_of("topics")
        drawing = build_map(blueprint)
        topic_x = {box.x for key, box in drawing.boxes.items() if key.startswith("topic_")}
        self.assertEqual(len(topic_x), 1)
        writer, reader = drawing.boxes["sender"], drawing.boxes["file:mail/reader.py"]
        self.assertLess(writer.x, next(iter(topic_x)))
        self.assertGreater(reader.x, next(iter(topic_x)))
        self.assertEqual([frame[0] for frame in drawing.frames], [FRAME["broker"]])

    def test_the_broker_box_is_the_frame_and_not_a_box(self) -> None:
        drawing = build_map(blueprint_of("topics"))
        self.assertNotIn("broker", drawing.boxes)
        self.assertEqual(drawing.frames[0][1], "broker")

    def test_around_a_broker_every_line_has_two_ends(self) -> None:
        boxes = self.boxes("w", "r", "t", "k")
        drawing = around_broker(boxes, {("w", "t", "publishes"): ["a:1"], ("t", "r", "consumes"): ["b:2"],
                                        ("k", "w", "uses"): ["c:3"]}, ["t"], ["k"])
        self.assertEqual(len(drawing.routes), 3)
        for _, _, points, _, _ in drawing.routes:
            self.assertEqual(len(points), 4)


class MapView(unittest.TestCase):
    def test_a_topic_says_what_is_missing_on_itself(self) -> None:
        drawing = build_map(blueprint_of("topics"))
        details = {box.title: box.detail for box in drawing.boxes.values() if box.kind == "topic"}
        texts = VIEW["texts"]
        self.assertEqual(details, {"orders": texts["topic"], "payments": texts["no_reader"], "audit-log": texts["no_use"]})

    def test_a_program_names_the_container_that_runs_it_and_a_file_its_language(self) -> None:
        drawing = build_map(blueprint_of("topics"))
        self.assertEqual(drawing.boxes["sender"].detail, "runs in sender")
        self.assertEqual(drawing.boxes["file:mail/reader.py"].detail, "Python")

    def test_a_thing_without_code_that_is_outside_the_project_says_so(self) -> None:
        drawing = build_map(blueprint_of("topics"))
        self.assertTrue(drawing.boxes["zookeeper"].external)
        self.assertEqual(drawing.boxes["zookeeper"].detail, VIEW["texts"]["service"])

    def test_the_whole_project_is_one_frame_when_no_part_of_it_is_related_to_it(self) -> None:
        drawing = build_map(blueprint_of("rootapp"))
        self.assertTrue(drawing.boxes["rootapp"].hidden)
        self.assertEqual(drawing.frames[0][1], "rootapp")

    def test_what_cannot_be_drawn_is_said_under_the_map(self) -> None:
        drawing = build_map(blueprint_of("topics"))
        self.assertTrue(any("mail/reader.py:3" in note for note in drawing.notes))
        self.assertGreaterEqual(drawing.height, VIEW["footer_line"] * len(drawing.notes))

    def test_a_folder_with_several_files_can_be_opened_and_what_is_inside_is_there(self) -> None:
        drawing = build_map(blueprint_of("rootapp"))
        opened = [box for box in drawing.boxes.values() if box.opens]
        self.assertFalse(opened and not drawing.views)
        for box in opened:
            view = drawing.views[box.opens]
            self.assertTrue(view.boxes)
            self.assertTrue(view.title)

    def test_the_problems_of_the_model_are_on_the_map(self) -> None:
        drawing = build_map(blueprint_of("topics"))
        self.assertEqual(drawing.problems, [])


class MapSvg(unittest.TestCase):
    def test_the_picture_is_well_formed_and_has_one_group_for_each_view(self) -> None:
        for name in ("topics", "rootapp", "flat"):
            with self.subTest(name=name):
                blueprint = blueprint_of(name)
                svg = render_map(blueprint)
                document = xml.dom.minidom.parseString(svg)
                groups = [node for node in document.getElementsByTagName("g") if node.getAttribute("class") == "view"]
                self.assertEqual(len(groups), 1 + len(build_map(blueprint).views))
                self.assertEqual(groups[0].getAttribute("id"), VIEW["ids"]["top"])
                self.assertTrue(all(group.getAttribute("display") == "none" for group in groups[1:]))

    def test_a_line_has_the_file_and_line_it_was_read_from(self) -> None:
        svg = render_map(blueprint_of("topics"))
        document = xml.dom.minidom.parseString(svg)
        titles = [path.getElementsByTagName("title")[0].firstChild.data for path in document.getElementsByTagName("path")
                  if path.getAttribute("class") == "link"]
        self.assertIn("web/pay.js:2", titles)
        self.assertTrue(all(":" in title for title in titles))

    def test_a_name_with_markup_in_it_is_written_as_text(self) -> None:
        blueprint = blueprint_of("topics")
        name = blueprint.name
        blueprint.name = '<b>"x" & y'
        try:
            svg = render_map(blueprint)
        finally:
            blueprint.name = name
        xml.dom.minidom.parseString(svg)
        self.assertNotIn("<b>", svg)

    def test_every_view_has_a_bar_with_a_search_a_switch_and_a_button(self) -> None:
        svg = render_map(blueprint_of("topics"))
        for word in ('class="search"', 'class="isolate"', 'class="clear"'):
            self.assertEqual(svg.count(word), 1 + len(build_map(blueprint_of("topics")).views))

    def test_the_script_has_its_settings_in_front_of_it(self) -> None:
        svg = render_map(blueprint_of("topics"))
        self.assertIn("const SETTINGS = ", svg)
        self.assertLess(svg.index("const SETTINGS"), svg.index("function"))

    def test_a_long_text_is_cut_and_a_path_keeps_its_end(self) -> None:
        mark = VIEW["ellipsis"]
        self.assertEqual(_clip("short", 10), "short")
        self.assertEqual(_clip("abcdefghijkl", 6), "abcde" + mark)
        self.assertEqual(_clip("aaaa/bbbb/cccc", 7), mark + "b/cccc")


if __name__ == "__main__":
    unittest.main()
