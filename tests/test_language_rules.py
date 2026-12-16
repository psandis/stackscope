"""What the language extensions say reaches the scan: file types, comments, declarations, paths and aliases."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from support import ROOT, EXTENSIONS

from stackscope.extensions import extensions
from stackscope.scan.file_types import is_known, kind_of, suffix_of, type_of, without_comments
from stackscope.scan.languages import languages
from stackscope.scan.supported import supported, supported_text

COMMENT_CASES = json.loads((ROOT / "tests" / "languages" / "comments.json").read_text(encoding="utf-8"))


class FileTypes(unittest.TestCase):
    def test_a_type_has_a_kind_and_a_name(self) -> None:
        for name, kind, label in (("a/main.py", "code", "Python"), ("x.TSX", "code", "TypeScript"), ("d.yml", "config", "YAML"),
                                  ("d.json", "data", "JSON"), ("r.md", "documentation", "Markdown"), ("m.tf", "config", "Terraform"),
                                  ("A.java", "code", "Java")):
            with self.subTest(name=name):
                self.assertEqual((kind_of(name), type_of(name)), (kind, label))

    def test_an_unknown_type_is_named_by_its_ending_or_its_name(self) -> None:
        self.assertEqual((kind_of("a.xyz"), type_of("a.xyz")), ("", ".xyz"))
        self.assertEqual((kind_of("LICENSE"), type_of("sub/LICENSE")), ("", "LICENSE"))
        self.assertFalse(is_known(".xyz"))
        self.assertTrue(is_known(".PY"))

    def test_the_ending_is_the_last_one_in_lower_case(self) -> None:
        self.assertEqual(suffix_of("a/b.TAR.GZ"), ".gz")
        self.assertEqual(suffix_of("a/.env"), "")

    def test_every_ending_has_one_kind_and_one_name(self) -> None:
        found = languages()
        for kind, types in found.kinds.items():
            for suffix, name in types.items():
                self.assertEqual(found.by_suffix[suffix], (kind, name))
        self.assertEqual(sum(len(types) for types in found.kinds.values()), len(found.by_suffix))

    def test_the_four_kinds_are_there(self) -> None:
        self.assertEqual(set(languages().kinds), {"code", "config", "data", "documentation"})


class Comments(unittest.TestCase):
    def test_each_case(self) -> None:
        for number, item in enumerate(COMMENT_CASES):
            with self.subTest(number=number, about=item["about"]):
                self.assertEqual(without_comments(item["file"], item["text"]), item["expected"])

    def test_the_lines_stay_where_they_were(self) -> None:
        for item in COMMENT_CASES:
            with self.subTest(about=item["about"]):
                self.assertEqual(without_comments(item["file"], item["text"]).count("\n"), item["text"].count("\n"))

    def test_every_language_with_comments_removes_what_its_own_marks_say(self) -> None:
        for item in extensions():
            comments = item.language.get("comments")
            if not comments:
                continue
            suffix = (comments.get("suffixes") or list(item.language.get("types", {})) or [""])[0]
            name = f"x{suffix}" if suffix else comments["names"][0]
            for mark in comments.get("line", []):
                with self.subTest(extension=item.name, mark=mark):
                    self.assertEqual(without_comments(name, f"keep {mark} gone\nnext\n"), "keep \nnext\n")
            for start, end in comments.get("block", []):
                with self.subTest(extension=item.name, block=start):
                    self.assertEqual(without_comments(name, f"keep {start} gone {end} more\n"), "keep  more\n")


class Gathering(unittest.TestCase):
    def test_every_extension_with_a_language_is_gathered(self) -> None:
        found = languages()
        for item in extensions():
            for suffix in item.language.get("types", {}):
                self.assertIn(suffix, found.by_suffix)

    def test_declarations_paths_and_aliases_are_compiled_with_their_endings(self) -> None:
        found = languages()
        endings = {suffix for rule, _ in found.declarations for suffix in rule["suffixes"]}
        self.assertTrue({".java", ".kt", ".scala", ".cs", ".swift", ".go", ".rb"} <= endings)
        self.assertEqual({suffix for rule, _ in found.paths for suffix in rule["suffixes"]},
                         {".rs", ".rb", ".php", ".java", ".py", ".properties", ".conf", ".yml", ".yaml", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"})
        self.assertEqual([rule["names"] for rule, _ in found.paths if rule.get("names")], [["Dockerfile"], ["Dockerfile"]])
        self.assertEqual({name for files, _, _ in found.aliases for name in files}, {"tsconfig.json", "jsconfig.json", "composer.json"})
        self.assertEqual(sorted(found.root_markers), ["Cargo.toml", "Gemfile", "build.gradle", "build.gradle.kts", "composer.json", "pom.xml"])
        self.assertEqual(found.end_comments, {".rb": "#[^\\n]*"})

    def test_the_same_extensions_give_the_same_object(self) -> None:
        self.assertIs(languages(), languages())

    def test_a_user_extension_adds_a_language(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "extensions" / "lua"
            folder.mkdir(parents=True)
            (folder / "extension.json").write_text(json.dumps({
                "name": "lua", "title": "Lua", "version": "1.0.0", "publisher": "x", "license": "MIT", "requires": ">=0.2.0",
                "type": "language",
                "language": {"kind": "code", "types": {".lua": "Lua"}, "comments": {"line": ["--"], "quotes": ["\""]}},
            }), encoding="utf-8")
            previous = os.environ["STACKSCOPE_HOME"]
            os.environ["STACKSCOPE_HOME"] = home
            try:
                self.assertEqual((kind_of("a.lua"), type_of("a.lua")), ("code", "Lua"))
                self.assertEqual(without_comments("a.lua", "x = 1 -- c\n"), "x = 1 \n")
            finally:
                os.environ["STACKSCOPE_HOME"] = previous
        self.assertEqual(kind_of("a.lua"), "")

    def test_a_language_that_breaks_the_contract_is_skipped_and_named(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "extensions" / "bad"
            folder.mkdir(parents=True)
            (folder / "extension.json").write_text(json.dumps({
                "name": "bad", "title": "Bad", "version": "1.0.0", "publisher": "x", "license": "MIT", "requires": ">=0.2.0",
                "type": "language", "language": {"kind": "code", "types": {".bad": "Bad"}, "declarations": [{"scope": "folder", "pattern": "("}]},
            }), encoding="utf-8")
            previous = os.environ["STACKSCOPE_HOME"]
            os.environ["STACKSCOPE_HOME"] = home
            try:
                self.assertEqual(kind_of("a.bad"), "")
            finally:
                os.environ["STACKSCOPE_HOME"] = previous


class Declarations(unittest.TestCase):
    def test_each_pattern_finds_a_name_in_a_sample(self) -> None:
        samples = {".java": "public class OrderService {", ".kt": "class OrderService", ".scala": "object OrderService",
                   ".cs": "public class OrderService", ".swift": "struct OrderService", ".go": "func Handle(w int) {",
                   ".rb": "  class OrderService"}
        found = languages()
        for suffix, line in samples.items():
            with self.subTest(suffix=suffix):
                rules = [pattern for rule, pattern in found.declarations if suffix in rule["suffixes"]]
                self.assertTrue(rules)
                match = rules[0].search(line)
                self.assertTrue(match and any(match.groups()), line)

    def test_a_declaration_has_a_scope(self) -> None:
        for rule, _ in languages().declarations:
            self.assertIn(rule["scope"], ("folder", "project"))


class Supported(unittest.TestCase):
    def test_the_list_of_file_types_is_the_one_of_the_extensions(self) -> None:
        found = supported()
        self.assertEqual({kind: sorted(set(types.values())) for kind, types in languages().kinds.items()}, found["file_types"])

    def test_every_extension_is_listed_once(self) -> None:
        names = [item["name"] for item in supported()["extensions"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), len(list(EXTENSIONS.glob("*/extension.json"))))

    def test_the_text_names_the_languages(self) -> None:
        text = supported_text()
        for word in ("Python", "TypeScript", "YAML", "Markdown", "Kafka"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
