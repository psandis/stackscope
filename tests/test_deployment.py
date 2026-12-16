"""The addresses of deployment files: when they make a link, and when they must not."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import ROOT  # noqa: F401  puts src on the import path

from stackscope.scan import scan_path


def workload(name: str, extra: str = "") -> str:
    return (f"apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: {name}\nspec:\n  template:\n    spec:\n"
            f"      containers:\n        - name: {name}\n{extra}")


SHARED = "          envFrom:\n            - configMapRef:\n                name: addresses\n"
ADDRESSES = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: addresses\ndata:\n"
             '  CART_ADDR: "cart:7000"\n  BILL_ADDR: "bill:7001"\n  SPRING_DATASOURCE_URL: jdbc:postgresql://db:5432/x\n')


def scanned(files: dict[str, str]):
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / "shop"
        for name, text in files.items():
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            (project / name).write_text(text, encoding="utf-8")
        (project / ".git").mkdir()
        return scan_path(project)


def linked(blueprint, source: str) -> dict[str, tuple]:
    return {item.target: (item.metadata.get("source_path"), item.metadata.get("line"), item.metadata.get("port"))
            for item in blueprint.relationships if item.source == source and item.type in ("uses", "depends_on")}


class SharedSettings(unittest.TestCase):
    FILES = {"k8s/addresses.yaml": ADDRESSES, "k8s/front.yaml": workload("front", SHARED),
             "k8s/cart.yaml": workload("cart"), "k8s/bill.yaml": workload("bill"), "k8s/db.yaml": workload("db"),
             "front/main.py": "import os\n\ncart = os.environ.get('CART_ADDR')\n", "front/requirements.txt": "flask\n"}

    def test_a_setting_the_code_reads_is_a_link_from_the_line_that_reads_it(self) -> None:
        self.assertEqual(linked(scanned(self.FILES), "front")["cart"], ("front/main.py", 3, 7000))

    def test_a_shared_setting_the_code_does_not_read_is_no_link(self) -> None:
        self.assertEqual(sorted(linked(scanned(self.FILES), "front")), ["cart"])


class OwnSettings(unittest.TestCase):
    def test_a_setting_written_for_the_workload_is_a_link_from_its_own_line(self) -> None:
        env = "          env:\n            - name: CART_ADDR\n              value: cart:7000\n"
        blueprint = scanned({"k8s/front.yaml": workload("front", env), "k8s/cart.yaml": workload("cart")})
        self.assertEqual(linked(blueprint, "front")["cart"], ("k8s/front.yaml", 11, 7000))

    def test_a_host_of_another_domain_is_not_the_service_of_that_name(self) -> None:
        env = "          env:\n            - name: API_URL\n              value: https://api.stripe.com/v1\n"
        blueprint = scanned({"k8s/front.yaml": workload("front", env), "k8s/api.yaml": workload("api")})
        self.assertEqual(linked(blueprint, "front"), {})

    def test_the_environment_of_a_compose_service_is_a_link(self) -> None:
        blueprint = scanned({"docker-compose.yml": "services:\n  web:\n    image: nginx\n    environment:\n"
                             "      - CACHE_HOST=cache\n  cache:\n    image: redis:8\n"})
        self.assertIn("cache", linked(blueprint, "web"))


COMPOSE = "services:\n  web:\n    build: ./web\n  cache:\n    image: redis:8\n  db:\n    image: postgres:18\n"


class AddressesInCode(unittest.TestCase):
    def link(self, name: str, code: str) -> dict:
        return linked(scanned({"docker-compose.yml": COMPOSE, f"web/{name}": code, "web/requirements.txt": "flask\n"}), "web")

    def test_a_client_that_is_given_the_server_by_name_is_a_link(self) -> None:
        for name, code, target in (("a.py", 'r = Redis(host="cache", db=0)\n', "cache"),
                                   ("a.cs", 'var r = OpenRedisConnection("cache");\n', "cache"),
                                   ("a.cs", 'var p = Open("Server=db;Username=u;");\n', "db"),
                                   ("a.js", "pool({connectionString: 'postgres://u:p@db/app'})\n", "db")):
            with self.subTest(code=code):
                self.assertEqual(self.link(name, code)[target][:2], (f"web/{name}", 1))

    def test_the_name_alone_is_no_link(self) -> None:
        for name, code in (("a.py", 'CACHE = "cache"\nlog(host_name, "db")\n'), ("a.py", "server = db;\n"),
                           ("a.cs", 'Console.WriteLine("cache");\n')):
            with self.subTest(code=code):
                self.assertEqual(self.link(name, code), {})


class ComposeLinks(unittest.TestCase):
    def test_links_say_a_start_order_also_with_an_alias(self) -> None:
        blueprint = scanned({"docker-compose.yml": "services:\n  web:\n    image: nginx\n    links:\n      - db:database\n      - cache\n"
                             "  db:\n    image: postgres:18\n  cache:\n    image: redis:8\n"})
        self.assertEqual(sorted(linked(blueprint, "web")), ["cache", "db"])


class OtherWaysToName(unittest.TestCase):
    def test_a_default_host_in_a_placeholder_is_the_server(self) -> None:
        blueprint = scanned({"docker-compose.yml": COMPOSE, "web/A.java": '@Value("${cache.service.host:cache}") String host;\n',
                             "web/pom.xml": "<project/>"})
        self.assertIn("cache", linked(blueprint, "web"))

    def test_a_mounted_gateway_configuration_is_the_service_that_mounts_it(self) -> None:
        blueprint = scanned({"compose.yaml": "services:\n  proxy:\n    image: nginx\n    volumes:\n      - ./proxy/nginx.conf:/etc/nginx/conf.d/default.conf\n"
                             "  web:\n    build: ./web\n", "proxy/nginx.conf": "server { listen 80; location / { proxy_pass http://web:8000; } }\n",
                             "web/a.py": "x = 1\n"})
        self.assertNotIn("nginx_gateway", blueprint.components)
        self.assertIn(("proxy", "web"), {(item.source, item.target) for item in blueprint.relationships})

    def test_a_configuration_a_dockerfile_copies_is_read_for_its_service(self) -> None:
        blueprint = scanned({"compose.yaml": "services:\n  proxy:\n    build: proxy\n  web:\n    image: nginx\n",
                             "proxy/Dockerfile": "FROM nginx\nCOPY conf /etc/nginx/conf.d/default.conf\n",
                             "proxy/conf": "server { location / { proxy_pass http://web:8000; } }\n"})
        self.assertIn("web", linked(blueprint, "proxy"))

    def test_the_proxy_of_a_package_file_is_a_link(self) -> None:
        blueprint = scanned({"compose.yaml": "services:\n  front:\n    build: front\n  back:\n    image: nginx\n",
                             "front/package.json": '{"name": "my-app", "proxy": "http://back:3000", "dependencies": {"a": "1"}}'})
        self.assertIn("back", linked(blueprint, "front"))

    def test_a_json_setting_the_code_reads_is_a_link(self) -> None:
        blueprint = scanned({"compose.yaml": "services:\n  api:\n    build: api\n  mongo:\n    image: mongo:8\n",
                             "api/config.json": '{"development": {"MONGODB_URI": "mongodb://mongo:27017/x"}}',
                             "api/db.js": "connect(process.env.MONGODB_URI)\n", "api/package.json": '{"name": "api", "dependencies": {"a": "1"}}'})
        self.assertIn("mongo", linked(blueprint, "api"))


class WhatAThingIs(unittest.TestCase):
    def test_a_volume_claim_of_the_same_name_does_not_say_what_a_workload_is(self) -> None:
        blueprint = scanned({"k8s/a-backup.yaml": "apiVersion: v1\nkind: PersistentVolumeClaim\nmetadata:\n  name: db\n",
                             "k8s/b.yaml": workload("db")})
        self.assertEqual(blueprint.components["db"].type, "service")


if __name__ == "__main__":
    unittest.main()
