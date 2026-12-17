"""Where an address is written decides whether it is a connection."""

import tempfile
import unittest
from pathlib import Path

from test_compose import drawn

from stackscope.scan import scan_path
from stackscope.scan.model_store import graph_from


def project(files: dict) -> set:
    compose = "services:\n  web:\n    build: ./web\n  db:\n    image: postgres\n  cache:\n    image: redis\n"
    return drawn({"docker-compose.yml": compose, **files})[1]


class InCodeTest(unittest.TestCase):
    def test_a_value_or_an_argument_is_a_connection(self):
        for line in ("URL = 'postgres://db:5432/shop'", "connect('postgres://app@db:5432/shop')",
                     "URL = 'jdbc:postgresql://db:5432/shop'", 'TEXT = "User Id=sa;Server=db;Database=x"'):
            with self.subTest(line=line):
                self.assertEqual(project({"web/app.py": line + "\n"}), {("web", "db")})

    def test_an_address_told_about_in_a_sentence_is_not(self):
        for line in ("HELP = 'example: postgres://db:5432/shop'", 'print("is db:5432 up?")',
                     'RAISE = "can\'t reach redis://cache now"'):
            with self.subTest(line=line):
                self.assertEqual(project({"web/app.py": line + "\n"}), set())


class SettingsTest(unittest.TestCase):
    def test_every_address_of_one_setting_counts(self):
        compose = ("services:\n  web:\n    build: ./web\n    environment:\n"
                   "      OPTIONS: -Da=postgres://db:5432 -Db=redis://cache:6379\n"
                   "  db:\n    image: postgres\n  cache:\n    image: redis\n")
        self.assertEqual(drawn({"docker-compose.yml": compose})[1], {("web", "db"), ("web", "cache")})

    def test_an_address_in_a_command_counts(self):
        compose = ("services:\n  web:\n    build: ./web\n    command: [\"run\", \"--to\", \"db:5432\"]\n"
                   "  db:\n    image: postgres\n")
        self.assertEqual(drawn({"docker-compose.yml": compose})[1], {("web", "db")})

    def test_an_example_file_stands_in_only_for_a_missing_one_and_only_for_what_is_read(self):
        compose = "services:\n  web:\n    build: ./web\n    env_file: .env\n  db:\n    image: postgres\n"
        files = {"docker-compose.yml": compose, ".env.example": "DB_HOST=db\n",
                 "web/app.js": "const host = process.env.DB_HOST\n"}
        self.assertEqual(drawn(files)[1], {("web", "db")})
        self.assertEqual(drawn({**files, ".env": "DB_HOST=localhost\n"})[1], set())
        self.assertEqual(drawn({**files, "web/app.js": "const x = 1\n"})[1], set())

    def test_a_config_map_mounted_as_files_and_a_long_pod_address(self):
        workload = ("apiVersion: apps/v1\nkind: %s\nmetadata:\n  name: %s\nspec:\n  template:\n    spec:\n"
                    "      containers:\n        - name: c\n          image: %s\n")
        manifest = "---\n".join([
            workload % ("Deployment", "web", "web") + "          volumeMounts: [{name: v, mountPath: /config}]\n"
            "      volumes:\n        - name: v\n          configMap:\n            name: conf\n",
            "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: conf\ndata:\n  app.yaml: |\n"
            "    # old: cache:6379\n    database: postgres://db-0.db.default.svc.cluster.local:5432\n",
            workload % ("StatefulSet", "db", "postgres"), workload % ("Deployment", "cache", "redis")])
        self.assertEqual(drawn({"k8s/app.yaml": manifest})[1], {("web", "db")})

    def test_a_settings_file_of_a_framework_and_the_full_name_of_a_gateway(self):
        compose = ("services:\n  shop:\n    build: ./shop\n  gateway:\n    image: nginx\n    volumes:\n"
                   "      - ./proxy:/etc/nginx/conf.d\n  stock:\n    build: ./stock\n")
        site = "server {\n  listen 80;\n  server_name api.shop.local;\n  location / {\n    proxy_pass http://stock;\n  }\n}\n"
        files = {"docker-compose.yml": compose, "proxy/site": site, "stock/pom.xml": "<project/>\n",
                 "shop/pom.xml": "<project/>\n",
                 "shop/src/main/resources/application.properties": "stock.url=http://api.shop.local/stock\n"}
        self.assertEqual(drawn(files)[1], {("shop", "gateway"), ("gateway", "stock")})


class OwnSettingsTest(unittest.TestCase):
    COMPOSE = "services:\n  web:\n    build: ./web\n  db:\n    image: postgres\n"
    SETTING = "db.url=postgres://db:5432/shop\n"

    def test_only_the_standard_place_holds_a_parts_own_settings(self):
        for place, lines in (("web/src/main/resources/application.properties", {("web", "db")}),
                             ("web/src/main/resources/shared/application.properties", set())):
            with self.subTest(place=place):
                files = {"docker-compose.yml": self.COMPOSE, "web/pom.xml": "<project/>\n", place: self.SETTING}
                self.assertEqual(drawn(files)[1], lines)


class BuildPathTest(unittest.TestCase):
    def test_saying_what_an_image_is_built_from_links_nothing(self):
        compose = "services:\n  cart:\n    build: services/cart\n  search:\n    build: external/search\n"
        files = {"shop/docker-compose.yml": compose, "shop/services/cart/a.py": "x = 1\n",
                 "shop/external/search/b.py": "y = 2\n"}
        with tempfile.TemporaryDirectory() as folder:
            for name, text in files.items():
                path = Path(folder) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            graph = graph_from(scan_path(folder))
        pairs = {(graph.nodes[s].name, graph.nodes[t].name) for s, t, _ in graph.links}
        self.assertNotIn(("search", "cart"), pairs)


class GatewayFileTest(unittest.TestCase):
    CONF = "server {\n  listen 80;\n  location / {\n    proxy_pass http://web:3000;\n  }\n}\n"
    COMPOSE = "services:\n  web:\n    build: ./web\n  nginx:\n    image: nginx\n    volumes:\n      - ./%s:/etc/nginx/x\n"

    def test_a_configuration_may_have_any_name(self):
        for name in ("proxy/nginx.conf", "proxy/default.conf.template", "proxy/site-settings", "proxy/app.tpl"):
            with self.subTest(name=name):
                boxes, lines = drawn({"docker-compose.yml": self.COMPOSE % name, name: self.CONF})
                self.assertEqual((boxes, lines), ({"web", "nginx"}, {("nginx", "web")}))

    def test_code_and_documents_that_show_one_are_not_one(self):
        compose = "services:\n  web:\n    build: ./web\n"
        for name, text in (("README.md", self.CONF), ("web/conf.py", "TEXT = '''\n" + self.CONF + "'''\n")):
            with self.subTest(name=name):
                self.assertEqual(drawn({"docker-compose.yml": compose, name: text}), ({"web"}, set()))


if __name__ == "__main__":
    unittest.main()
