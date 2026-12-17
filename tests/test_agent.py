"""Layout proposals must preserve model data and the ability to reproduce a view."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import ROOT, SOURCE

from stackscope.agent import polish, select_model
from stackscope.agent.providers import PROVIDERS, propose
from stackscope.model.persistence import build_default_view_state, load_view_state
from stackscope.render import render_html, render_map
from stackscope.scan import scan_path


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.blueprint = scan_path(ROOT / "examples/event-flow")
        self.view = build_default_view_state(self.blueprint)

    def test_opt_in_and_default_command(self):
        env = {**os.environ, "PYTHONPATH": str(SOURCE)}
        command = [sys.executable, "-B", "-m", "stackscope", "draw", self.blueprint.root_path]
        plain = subprocess.run(command, env=env, capture_output=True, text=True, check=True)
        self.assertTrue(plain.stdout.startswith("graph TD"))
        self.assertFalse(plain.stderr)
        local = subprocess.run(command + ["--agent"], env=env, capture_output=True, text=True, check=True)
        self.assertTrue(local.stdout.startswith("<svg"))
        self.assertEqual(json.loads(local.stderr)["provider"], "local")

    def test_model_selection(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "default"}):
            self.assertEqual(select_model("openai", None), ("openai", "default"))
            self.assertEqual(select_model("openai:override", None), ("openai", "override"))
            self.assertEqual(select_model("openai", "override"), ("openai", "override"))
            self.assertEqual(select_model("ollama:model:tag", None), ("ollama", "model:tag"))
            with self.assertRaises(ValueError):
                select_model("openai:a", "b")

    def test_local_polish_and_replay_through_cli(self):
        with tempfile.TemporaryDirectory() as work:
            view = Path(work) / "view.json"
            command = [sys.executable, "-B", "-m", "stackscope", "draw", self.blueprint.root_path, "--format", "map"]
            env = {**os.environ, "PYTHONPATH": str(SOURCE)}
            result = subprocess.run(command + ["-agent", "local", "--agent-iterations", "3", "--view-out", str(view)],
                                    env=env, capture_output=True, text=True, check=True)
            report = json.loads(result.stderr)
            self.assertLess(report["after"][1], report["before"][1])
            self.assertEqual(report["after"][0], 0)
            self.assertEqual(result.stdout.strip(), render_map(self.blueprint, load_view_state(view)))
            replay = subprocess.run(command + ["--view", str(view)], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout, replay.stdout)

    def test_model_cannot_drop_cards_or_change_blueprint(self):
        before = json.dumps(self.blueprint.to_dict())
        with patch("stackscope.agent.propose", return_value=[[0, 0]]):
            with self.assertRaisesRegex(ValueError, "lane"):
                polish(self.blueprint, self.view, "openai", 2)
        self.assertEqual(json.dumps(self.blueprint.to_dict()), before)

    def test_unchanged_response_stops_after_one_call(self):
        def unchanged(provider, payload, model):
            self.assertEqual(set(payload), {"lanes", "edges", "crossings"})
            self.assertNotIn("event", json.dumps(payload))
            return payload["lanes"]

        with patch("stackscope.agent.propose", side_effect=unchanged) as mock:
            view, report = polish(self.blueprint, self.view, "openai", 3)
        mock.assert_called_once()
        self.assertEqual(report["accepted"], 0)
        self.assertEqual(view, self.view)

    def test_provider_requests_and_responses(self):
        answer = {"lanes": [[1, 0]]}
        response = {"choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}]}
        for provider, (base, variable) in PROVIDERS.items():
            with self.subTest(provider=provider), patch.dict(os.environ, {variable: "test-key"} if variable else {}):
                with patch("stackscope.agent.providers.urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as send:
                    self.assertEqual(propose(provider, {"lanes": [[0, 1]]}, "test-model"), answer["lanes"])
                    request = send.call_args.args[0]
                    self.assertEqual(request.full_url, base + "/chat/completions")
                    self.assertEqual(request.get_header("Authorization"), "Bearer test-key" if variable else None)

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_preview_bundle_keeps_hidden_positions_and_full_graph(self):
        self.view.metadata["map_order"] = ["event_engine", "event_admin"]
        html = render_html(self.blueprint, self.view)
        script = html.split("<script>", 1)[1].rsplit("</script>", 1)[0]
        subprocess.run(["node", "--check"], input=script, text=True, check=True)
        setup = script[script.index("const fullBlueprint"):script.index("const style =")]
        export = script[script.index("function currentViewStatePayload"):script.index("function componentClasses")]
        body = """
        const cloneSeedMap = source => new Map(source);
        const seededViewNodes = new Map(initialView.nodes.map(node => [node.id, node]));
        const layoutPositions = new Map();
        const hiddenIds = new Set(initialView.hidden_components);
        const components = fullBlueprint.components;
        const filteredComponentIds = () => new Set();
        const blueprintName = fullBlueprint.name, blueprintRootPath = fullBlueprint.root_path, zoomLevel = 1;
        console.log(JSON.stringify(currentViewBundle()));
        """
        result = subprocess.run(["node"], input=setup + export + body, capture_output=True, text=True, check=True)
        bundle = json.loads(result.stdout)
        self.assertEqual(bundle["blueprint"], self.blueprint.to_dict())
        self.assertEqual(set(bundle["view_state"]["hidden_components"]), set(self.blueprint.components))
        self.assertEqual(bundle["view_state"]["nodes"], self.view.to_dict()["nodes"])
        self.assertEqual(bundle["view_state"]["metadata"]["map_order"], self.view.metadata["map_order"])
