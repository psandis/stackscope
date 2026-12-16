"""Nothing is drawn that no file says: no link from a guess, and separate things stay separate."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import ROOT  # noqa: F401  puts src on the import path

from stackscope.render.system import build_system
from stackscope.scan import scan_path


def scanned(files: dict[str, str]):
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / "shop"
        for name, text in files.items():
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            (project / name).write_text(text, encoding="utf-8")
        (project / ".git").mkdir()
        return scan_path(project)


def links(blueprint, kind: str = "") -> set[tuple[str, str]]:
    return {(item.source, item.target) for item in blueprint.relationships
            if (not kind or item.type == kind) and not item.metadata.get("model_created")}


APP = {"package.json": '{"name": "shop", "dependencies": {"express": "1"}}'}
WORKFLOW = "name: CI\njobs:\n  build:\n    steps:\n      - "


class NotInvented(unittest.TestCase):
    def test_a_workflow_builds_only_what_it_names(self) -> None:
        compose = "services:\n  alpha:\n    build: ./alpha\n  beta:\n    build: ./beta\n"
        nothing = scanned({"docker-compose.yml": compose, ".github/workflows/ci.yml": WORKFLOW + "run: echo test\n"})
        self.assertEqual(links(nothing, "builds"), set())
        one = scanned({"docker-compose.yml": compose, ".github/workflows/ci.yml": WORKFLOW + "with:\n          context: ./alpha\n"})
        self.assertEqual({target for _, target in links(one, "builds")}, {"alpha"})

    def test_a_host_in_a_sentence_is_not_a_technology(self) -> None:
        self.assertNotIn("tech_anthropic", scanned({**APP, "a.js": 'const title = "api.anthropic.com usage"\n'}).components)
        self.assertIn("tech_anthropic", scanned({**APP, "a.js": 'fetch("https://api.anthropic.com/v1")\n'}).components)

    def test_a_dependency_of_another_package_is_not_the_applications(self) -> None:
        blueprint = scanned({**APP, "tools/unrelated/requirements.txt": "pika==1\n", "tools/unrelated/x.py": "x = 1\n"})
        self.assertNotIn(("shop", "tech_rabbitmq"), links(blueprint))

    def test_an_example_setting_is_a_call_only_when_code_reads_it(self) -> None:
        env = {".env.example": "STRIPE_API_KEY=demo\n"}
        self.assertEqual(links(scanned({**APP, **env, "a.js": "x\n"}), "calls"), set())
        self.assertEqual(links(scanned({**APP, **env, "a.js": "k = process.env.STRIPE_API_KEY\n"}), "calls"), {("shop", "stripe")})


class Upstreams(unittest.TestCase):
    def test_a_group_of_servers_is_not_a_thing_and_each_server_is_reached(self) -> None:
        compose = "services:\n  proxy:\n    build: proxy\n  web1:\n    image: nginx\n  web2:\n    image: nginx\n"
        conf = "upstream balancer {\n  server web1:5000;\n  server web2:5000;\n}\nserver { location / { proxy_pass http://balancer; } }\n"
        blueprint = scanned({"docker-compose.yml": compose, "proxy/nginx.conf": conf, "proxy/Dockerfile": "FROM nginx\nCOPY nginx.conf /etc/nginx/conf.d/default.conf\n"})
        self.assertNotIn("balancer", blueprint.components)
        self.assertLessEqual({("proxy", "web1"), ("proxy", "web2")}, links(blueprint))


class NotJoined(unittest.TestCase):
    def test_two_gateway_configurations_are_two_gateways(self) -> None:
        server = "server { listen 80; location / { proxy_pass http://one:1; } }\n"
        blueprint = scanned({"a/nginx.conf": server, "b/nginx.conf": server})
        self.assertEqual(sum(item.type == "gateway" for item in blueprint.components.values()), 2)

    def test_two_packages_with_names_alike_stay_two(self) -> None:
        blueprint = scanned({"a/package.json": '{"name": "client", "dependencies": {"x": "1"}}',
                             "b/package.json": '{"name": "client-service", "dependencies": {"y": "1"}}'})
        self.assertEqual(sum(item.type == "application" for item in blueprint.components.values()), 2)

    def test_what_a_test_or_example_folder_holds_is_not_in_the_project(self) -> None:
        blueprint = scanned({"main.py": "x = 1\n", "examples/demo/docker-compose.yml": "services:\n  demo_only:\n    image: nginx\n"})
        self.assertFalse([key for key in blueprint.components if "demo_only" in key])

    def test_only_what_runs_is_said_to_run_as_a_workload(self) -> None:
        blueprint = scanned({"k8s/a.yaml": "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: settings\n"})
        notes = [note for card in build_system(blueprint).cards.values() for note in card.notes]
        self.assertEqual(notes, [])


if __name__ == "__main__":
    unittest.main()
