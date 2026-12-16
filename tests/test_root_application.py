"""An application at the project root, and the comment rules."""

from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.render.map_data import VIEW
from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.scan.file_types import is_left_out, without_comments


class RootApplication(unittest.TestCase):
    def test_lines_start_from_the_application_and_end_in_the_database(self) -> None:
        with prepared(dict(cases())["rootapp"]) as project:
            drawing = build_map(scan_path(project))
        for box in drawing.boxes.values():
            self.assertLessEqual(box.x + VIEW["layout"]["card_width"], drawing.width)
            self.assertLessEqual(box.y + VIEW["layout"]["card_height"], drawing.height)
        ends = [(drawing.boxes[source], drawing.boxes[target]) for source, target, *_ in drawing.routes]
        self.assertIn((VIEW["texts"]["application"], "mysql"), [(source.detail, target.title) for source, target in ends])
        self.assertEqual([target.path for _, target in ends if "db/mysql" in target.path], [])


class Comments(unittest.TestCase):
    def test_code_after_a_comment_stays_and_line_numbers_hold(self) -> None:
        self.assertEqual(without_comments("A.java", "/*\n * a\n */\nimport a.B;\n// b\nc();"), "\n\n\nimport a.B;\n\nc();")
        self.assertEqual(without_comments("a.html", "<!--\nx\n-->\n<p>"), "\n\n\n<p>")
        self.assertEqual(without_comments("a.php", "#[Entity]\n# note"), "#[Entity]\n")
        self.assertEqual(without_comments("a.c", "#include <a.h>"), "#include <a.h>")

    def test_a_comment_at_the_end_of_a_line_goes_but_the_code_before_it_stays(self) -> None:
        for name, text, expected in (
            ("a.java", 'call("x"); // call("y")', 'call("x"); '),
            ("a.py", 'call("x")  # call("y")', 'call("x")  '),
            ("a.js", "call('x') // call('y')", "call('x') "),
            ("a.go", 'call("x") // call("y")', 'call("x") '),
            ("a.rs", "let a: &'static str = \"x\"; // call(\"y\")", "let a: &'static str = \"x\"; "),
            ("a.yml", "key: value # note", "key: value "),
            ("a.sql", "select 1 -- note", "select 1 "),
            ("a.java", "a(/* note */ b);", "a( b);"),
        ):
            with self.subTest(name=name, text=text):
                self.assertEqual(without_comments(name, text), expected)

    def test_a_mark_inside_a_string_is_not_a_comment(self) -> None:
        for name, text in (
            ("a.java", 'url = "http://example.com"; // note'),
            ("a.py", 'text = "a # b"  # note'),
            ("a.js", "path = `src/*/a` // note"),
            ("a.sh", 'echo "$#" ${#list[@]}  # note'),
            ("a.yml", 'key: "a # b" # note'),
            ("a.yml", "key: a#b # note"),
        ):
            with self.subTest(name=name, text=text):
                stripped = without_comments(name, text)
                self.assertNotIn("note", stripped)
                self.assertTrue(stripped.rstrip().endswith(('"http://example.com";', '"a # b"', "`src/*/a`", "${#list[@]}", "a#b")), stripped)


class LeftOutFolders(unittest.TestCase):
    def test_a_package_name_is_not_an_example_folder(self) -> None:
        self.assertTrue(is_left_out("examples/demo/a.py"))
        self.assertTrue(is_left_out("src/test/java/a/A.java"))
        self.assertTrue(is_left_out("examples/x/src/main/java/A.java"))
        self.assertFalse(is_left_out("src/main/java/io/confluent/examples/A.java"))


if __name__ == "__main__":
    unittest.main()
