"""What leaves the machine with --agent-share-code, and templated deployment files."""

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stackscope.agent import discovery
from stackscope.scan import scan_path

COMPOSE = "services:\n  web:\n    build: ./web\n  billing:\n    image: billing\n"


def project(folder: str, files: dict) -> None:
    for name, text in files.items():
        path = Path(folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class SharedCodeTest(unittest.TestCase):
    def sent(self, name: str, code: str) -> str:
        requests = []
        with tempfile.TemporaryDirectory() as folder:
            project(folder, {"docker-compose.yml": COMPOSE, f"web/{name}": code})
            with patch.object(discovery, "request_json", lambda provider, payload, *_: requests.append(payload) or []):
                discovery.discover(scan_path(folder), "openai", "model", [], True)
        return json.dumps(requests, ensure_ascii=False)

    def test_no_text_of_the_code_is_sent_except_the_name_of_the_target(self):
        cases = {
            "a.py": "client.invoke('billing', password='S3CRET', token=\"T0KEN\")\n",
            "b.py": "client.invoke('billing', header=f'Bearer T0KEN', key='S3CRET')\n",
            "c.js": "client.invoke('billing', { auth: `S3CRET`, note: \"it's T0KEN\" })\n",
            "d.js": "client.invoke('billing', 'S3CRET'); // T0KEN\n",
        }
        for name, code in cases.items():
            with self.subTest(name=name):
                sent = self.sent(name, code)
                self.assertIn("billing", sent)
                self.assertNotIn("S3CRET", sent)
                self.assertNotIn("T0KEN", sent)

    def test_an_unquoted_value_is_hidden(self):
        self.assertEqual(discovery._redacted("run API_KEY=S3CRET client", "billing"), "run API_KEY=… client")


class TemplatedFilesTest(unittest.TestCase):
    def test_a_template_is_read_where_it_is_written_and_makes_no_noise(self):
        chart = ("{{- if .Values.on }}\napiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: cart\n"
                 "  labels:\n    {{- include \"x\" . }}\n{{- end }}\n")
        nameless = "apiVersion: v1\nkind: Service\nmetadata:\n  name: {{ .Values.name }}\n"
        unreadable = "{{- range .x }}\n  - a: b\n c: {{ . }}\n{{- end }}\n  : [\n"
        errors = StringIO()
        with tempfile.TemporaryDirectory() as folder, redirect_stderr(errors):
            project(folder, {"k8s/cart.yaml": chart, "k8s/named.yaml": nameless, "k8s/other.yaml": unreadable})
            names = {item.name for item in scan_path(folder).components.values() if "kubernetes" in item.tags}
        self.assertEqual(names, {"cart"})
        self.assertEqual(errors.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
