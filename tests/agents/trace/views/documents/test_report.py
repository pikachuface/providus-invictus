import shutil
import subprocess
from pathlib import Path
from unittest import TestCase

from tests.agents.trace.views.documents.page import load_report
from tools.agents.trace.views.documents.page import render_report


class BrowserTests(TestCase):
    def setUp(self):
        self.report = load_report()

    def test_filter(self):
        """Filter simulation - Hide and restore the selected diff"""
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is needed for the DOM simulation.")
        simulation = Path(__file__).with_name("filter.js")
        html = render_report(self.report)
        script = html.split("<script>")[1].split("</script>")[0]

        result = subprocess.run(
            [node, simulation], input=script, text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
