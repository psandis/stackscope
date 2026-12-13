"""Click through the browser preview in headless Chrome. Skipped when Chrome is not installed."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from html import unescape
from pathlib import Path
from unittest import TestCase, skipUnless

from stackscope.render import render_html
from stackscope.scan import scan_path


ROOT = Path(__file__).resolve().parents[1]
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME = (
    os.environ.get("CHROME")
    or shutil.which("google-chrome")
    or shutil.which("chromium")
    or (MAC_CHROME if Path(MAC_CHROME).exists() else None)
)

CATCH_ERRORS = """<script>
  window.testErrors = [];
  window.testBlobs = [];
  window.addEventListener("error", (event) => window.testErrors.push(String(event.message)));
  window.addEventListener("unhandledrejection", (event) => window.testErrors.push(String(event.reason)));
  URL.createObjectURL = (blob) => { window.testBlobs.push(blob); return "blob:test"; };
  HTMLAnchorElement.prototype.click = function () {};
</script>"""

CLICK_THROUGH = """<script>
window.addEventListener("load", () => setTimeout(async () => {
  const byId = (id) => document.getElementById(id);
  const nodes = () => document.querySelectorAll("#diagram-root g.node").length;
  const click = (element) => element.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const result = { start: nodes() };
  try {
    click(byId("toggle-hide-libraries")); result.withoutLibraries = nodes(); click(byId("toggle-hide-libraries"));
    click(byId("toggle-hide-delivery")); result.withoutDelivery = nodes(); click(byId("toggle-hide-delivery"));
    const type = document.querySelector('.type-filter[data-component-type="datastore"]');
    click(type); result.datastoresOnly = nodes(); click(type);
    const search = byId("component-search");
    search.value = "redis"; search.dispatchEvent(new Event("input", { bubbles: true }));
    result.listedForRedis = Array.from(document.querySelectorAll(".component-item")).filter((item) => item.offsetParent).length;
    search.value = ""; search.dispatchEvent(new Event("input", { bubbles: true }));
    click(byId("zoom-in")); result.zoomedIn = byId("zoom-reset").parentElement.textContent.includes("110%") || location.search.includes("zoom=");
    click(byId("zoom-reset"));
    click(byId("sidebar-toggle")); result.toolsHidden = location.search.includes("tools=0"); click(byId("sidebar-toggle"));
    click(byId("reset-view")); result.afterReset = nodes();
    for (const id of ["export-mermaid", "export-html", "export-view", "export-json"]) click(byId(id));
    const texts = await Promise.all(window.testBlobs.map((blob) => blob.text()));
    result.exports = texts.map((text) => text.length > 100);
    result.viewNodes = JSON.parse(texts[2]).nodes.length;
  } catch (error) {
    window.testErrors.push(String(error));
  }
  result.errors = window.testErrors;
  const output = document.createElement("pre");
  output.id = "test-result";
  output.textContent = JSON.stringify(result);
  document.body.appendChild(output);
}, 500));
</script>"""


@skipUnless(CHROME, "Chrome is not installed")
class PreviewBrowserTests(TestCase):
    def test_preview_controls_work(self) -> None:
        blueprint = scan_path(ROOT / "examples" / "sample-app")
        page = render_html(blueprint).replace("<head>", "<head>" + CATCH_ERRORS, 1)
        head, _, tail = page.rpartition("</body>")
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preview.html"
            path.write_text(head + CLICK_THROUGH + "</body>" + tail, encoding="utf-8")
            dom = subprocess.run(
                [CHROME, "--headless", "--disable-gpu", "--virtual-time-budget=10000", "--dump-dom", path.as_uri()],
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout

        match = re.search(r'<pre id="test-result">(.*?)</pre>', dom, flags=re.DOTALL)
        self.assertIsNotNone(match, "the preview script did not finish")
        result = json.loads(unescape(match[1]))
        components = blueprint.components.values()
        total = len(blueprint.components)
        by_type = lambda *types: sum(component.type in types for component in components)

        self.assertEqual(result["errors"], [])
        self.assertEqual(result["start"], total)
        self.assertEqual(result["withoutLibraries"], total - by_type("library"))
        self.assertEqual(result["withoutDelivery"], total - by_type("pipeline", "automation"))
        self.assertEqual(result["datastoresOnly"], by_type("datastore"))
        self.assertGreaterEqual(result["listedForRedis"], 1)
        self.assertTrue(result["zoomedIn"])
        self.assertTrue(result["toolsHidden"])
        self.assertEqual(result["afterReset"], total)
        self.assertEqual(result["exports"], [True, True, True, True])
        self.assertEqual(result["viewNodes"], total)
