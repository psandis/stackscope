"""When a piece of text is a reference to a file or package, and when it is only a word."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import ROOT  # noqa: F401  puts src on the import path

from stackscope.scan.inventory import take_inventory


def references(files: dict[str, str]) -> set[tuple[str, str]]:
    with tempfile.TemporaryDirectory() as temporary:
        for name, text in files.items():
            path = Path(temporary) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return {(source, target) for source, target, _, _ in take_inventory(temporary)["references"]}


PACKAGE = {"contacts/pyproject.toml": '[project]\nname = "contacts"\n', "contacts/c.py": "x = 1\n"}


class NotAReference(unittest.TestCase):
    def test_a_string_that_is_a_package_name_is_only_a_string(self) -> None:
        found = references({**PACKAGE, "web/a.py": 'CONTACTS_NAME = "contacts"\n'})
        self.assertNotIn(("web/a.py", "contacts"), found)

    def test_a_path_that_only_ends_like_a_file_is_not_that_file(self) -> None:
        found = references({"tool/load.py": 'url = "users/list"\n', "service/users/list.py": "x = 1\n"})
        self.assertEqual(found, set())

    def test_a_variable_named_like_a_class_is_not_that_class(self) -> None:
        found = references({"A/User.cs": "class Customer { }\n", "B/Page.cs": "class Page { void F() { var x = Customer; } }\n"})
        self.assertNotIn(("B/Page.cs", "A/User.cs"), found)

    def test_the_parent_of_a_maven_module_is_not_its_name(self) -> None:
        found = references({"svc-a/pom.xml": "<project><parent><artifactId>base</artifactId></parent>"
                            "<artifactId>alpha</artifactId></project>", "web/w.py": "import base\n"})
        self.assertNotIn(("web/w.py", "svc-a"), found)


class AReference(unittest.TestCase):
    def test_a_rust_use_list_names_the_files_that_declare_each_name(self) -> None:
        found = references({"Cargo.toml": '[package]\nname = "my-app"\n', "src/lib.rs": "mod db;\nmod frame;\n",
                            "src/db.rs": "pub struct Db;\n", "src/frame.rs": "pub enum Frame { A }\n",
                            "src/run.rs": "use crate::{Db, Frame};\n", "src/bin/cli.rs": "use my_app::frame::Frame;\n"})
        for pair in (("src/run.rs", "src/db.rs"), ("src/run.rs", "src/frame.rs"), ("src/bin/cli.rs", "src/frame.rs")):
            self.assertIn(pair, found)

    def test_what_a_dockerfile_copies_and_starts_is_referred_to(self) -> None:
        found = references({"svc/Dockerfile": "FROM python\nCOPY requirements.txt ./r.txt\nCMD [\"python\", \"app.py\"]\n",
                            "svc/requirements.txt": "flask\n", "svc/app.py": "x = 1\n"})
        self.assertLessEqual({("svc/Dockerfile", "svc/requirements.txt"), ("svc/Dockerfile", "svc/app.py")}, found)

    def test_a_view_name_is_the_view_file(self) -> None:
        found = references({"composer.json": "{}", "routes/web.php": "<?php return view('pages.home');\n",
                            "resources/views/pages/home.blade.php": "<p/>\n"})
        self.assertIn(("routes/web.php", "resources/views/pages/home.blade.php"), found)

    def test_an_import_and_a_package_file_name_a_package(self) -> None:
        found = references({**PACKAGE, "web/a.py": "import contacts\n",
                            "app/package.json": '{"dependencies": {"contacts": "1"}}\n',
                            "app/b.js": "import {\n  x\n} from \"contacts\";\n"})
        for source in ("web/a.py", "app/package.json", "app/b.js"):
            self.assertIn((source, "contacts"), found)

    def test_a_class_used_as_a_type_is_that_class(self) -> None:
        for code in ("Customer Find(int id) { return null; }", "var x = new Customer();", "List<Customer> all;"):
            with self.subTest(code=code):
                found = references({"A/User.cs": "class Customer { }\n", "B/Page.cs": f"class Page {{ {code} }}\n"})
                self.assertIn(("B/Page.cs", "A/User.cs"), found)

    def test_a_spring_view_name_is_its_template(self) -> None:
        found = references({"pom.xml": "<project/>", "src/main/resources/templates/admin/list.html": "<p/>",
                            "src/main/java/A.java": 'class A { String f() { return "admin/list"; } }\n'})
        self.assertIn(("src/main/java/A.java", "src/main/resources/templates/admin/list.html"), found)


if __name__ == "__main__":
    unittest.main()
