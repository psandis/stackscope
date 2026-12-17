"""Discovery requires evidence, explicit approval and reproducible output."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from support import SOURCE
from stackscope.agent.discovery import discover
from stackscope.cli import main
from stackscope.model.persistence import load_blueprint
from stackscope.scan import scan_path
from stackscope.scan.model_store import graph_from


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.root = self.work / "project"
        (self.root / "web").mkdir(parents=True)
        (self.root / "compose.yml").write_text("services:\n  web:\n    build: ./web\n  billing:\n    image: app\n")
        self.code = self.root / "web/app.py"
        self.code.write_text('host = "billing"\nrequests.get(f"http://{host}:8080")\n')

    def draw(self, source, *args):
        with patch.object(sys, "argv", ["stackscope", "draw", str(source), *args]), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(), 0)
            return out.getvalue(), err.getvalue()

    def test_approval_and_replay(self):
        bundle = self.work / "project.json"
        report = self.work / "report.json"
        args = ["-agent", "--agent-mode", "discover", "--agent-report", str(report), "--bundle-out", str(bundle)]
        _, stderr = self.draw(self.root, *args)
        self.assertFalse(stderr)
        self.assertFalse(graph_from(load_blueprint(bundle)).links)
        item, = json.loads(report.read_text())["suggestions"]
        self.assertEqual((item["source_path"], item["line"], item["bindings"]), ("web/app.py", 2, [1]))
        svg, log = self.draw(self.root, "--agent", "--agent-mode", "full", "--accept", item["id"],
                             "--bundle-out", str(bundle))
        self.assertIn("layout", json.loads(log))
        saved = load_blueprint(bundle)
        self.assertIn((item["source"], item["target"], "uses"), graph_from(saved).links)
        self.assertEqual(saved.relationships[-1].metadata["agent_id"], item["id"])
        self.assertEqual(self.draw(bundle, "--format", "map")[0], svg)
        self.code.write_text(self.code.read_text() + "# modified\n")
        with self.assertRaisesRegex(SystemExit, "stale"):
            self.draw(self.root, *args, "--accept", item["id"])

    def test_model_boundaries(self):
        bp = scan_path(self.root)
        with patch("stackscope.agent.discovery.request_json", return_value=[0]) as model:
            result, report = discover(bp, "openai", "example", [], False)
            self.assertTrue(report["suggestions"][0]["model_supported"])
            self.assertEqual(result.relationships, bp.relationships)
            payload = json.dumps(model.call_args.args[1])
            for value in ("billing", "requests", "web", "app.py"):
                self.assertNotIn(value, payload)
            for invalid in ([True], [-1], [1], ["0"]):
                model.return_value = invalid
                with self.assertRaisesRegex(ValueError, "index"):
                    discover(bp, "openai", "example", [], False)

    def test_custom_client(self):
        self.code.write_text('client.invoke("billing")\n')
        bp = scan_path(self.root)
        self.assertFalse(discover(bp, "local", None, [], False)[1]["suggestions"])
        with patch("stackscope.agent.discovery.request_json", return_value=[]) as model:
            self.assertFalse(discover(bp, "ollama", "example", [], True)[1]["suggestions"])
            self.assertIn("invoke", str(model.call_args.args[1]))
            model.return_value = [0]
            item, = discover(bp, "ollama", "example", [], True)[1]["suggestions"]
            self.assertEqual(item["match"], "custom")

        result, _ = discover(bp, "local", None, [item["id"]], False)
        self.assertIn((item["source"], item["target"], "uses"), graph_from(result).links)

    def test_nested_repository_and_symlink_are_excluded(self):
        (self.code.parent / ".git").mkdir()
        self.assertFalse(discover(scan_path(self.root), "local", None, [], False)[1]["suggestions"])
        (self.code.parent / ".git").rmdir()
        bp = scan_path(self.root)
        outside = self.work / "private.py"
        self.code.rename(outside)
        self.code.symlink_to(outside)
        self.assertFalse(discover(bp, "local", None, [], False)[1]["suggestions"])

    def test_options_are_explicit(self):
        for args in (["--agent", "--accept", "x"], ["--agent-mode", "discover"],
                     ["--agent", "--agent-mode", "discover", "--agent-share-code"],
                     ["--agent", "--agent-report", "same", "--out", "same"]):
            with self.assertRaises(SystemExit) as failure:
                self.draw(self.root, *args)
            self.assertEqual(failure.exception.code, 2)

    def test_javascript_template(self):
        self.code.rename(self.code.with_suffix(".js"))
        self.code.with_suffix(".js").write_text('const host = "billing";\nfetch(`http://${host}/api`);\n')
        item, = discover(scan_path(self.root), "local", None, [], False)[1]["suggestions"]
        self.assertEqual((item["line"], item["bindings"]), (2, [1]))

    def test_skip_dynamic_and_comments(self):
        self.code.write_text('# client.connect("billing")\nhost="billing"\nhost=get_host()\nclient.connect(host)\n')
        self.assertFalse(discover(scan_path(self.root), "local", None, [], False)[1]["suggestions"])

    def test_topic(self):
        (self.root / "reader").mkdir()
        (self.root / "compose.yml").write_text("services:\n  web:\n    build: ./web\n  reader:\n    build: ./reader\n")
        (self.root / "reader/app.py").write_text('from kafka import KafkaConsumer\nconsumer = KafkaConsumer("orders")\n')
        self.code.write_text('prefix = "ord"\nbus.publish(prefix + "ers", data)\n')
        bp = scan_path(self.root)
        _, report = discover(bp, "local", None, [], False)
        item, = report["suggestions"]
        self.assertEqual(item["type"], "publishes")
        self.assertTrue(any("no publisher" in issue for issue in report["review"]))
        _, approved = discover(bp, "local", None, [item["id"]], False)
        self.assertFalse(any("no publisher" in issue for issue in approved["review"]))
