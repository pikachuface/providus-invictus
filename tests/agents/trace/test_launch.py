import json
import subprocess
import sys
from stat import S_IMODE

from tests.agents.trace.fixtures.trial import EXCLUDED, ROOT, Trial


LAUNCHER = ROOT / "bin/trace"
LAUNCHER_USAGE = """Usage: ./bin/trace select CASE.json EVIDENCE.json
       ./bin/trace render EVIDENCE.json REPORT.html

Use the full path to the launcher from outside its checkout.
"""
LEGACY_USAGE = """Usage: python3 -m tools.agents.trace
    select CASE.json EVIDENCE.json
    render EVIDENCE.json REPORT.html
"""


class LauncherTests(Trial):
    def launch(self, *args):
        environment = self.environment.copy()
        environment["PYTHONPATH"] = str(self.directory)
        return subprocess.run(
            [LAUNCHER, *args],
            cwd=self.directory,
            env=environment,
            capture_output=True,
            text=True,
        )

    def test_help(self):
        """Help - Show both commands without reading evidence"""
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                result = self.launch(flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, LAUNCHER_USAGE)
                self.assertEqual(result.stderr, "")

    def test_slashless_launcher(self):
        """Help - Run sh trace from the launcher's directory"""
        result = subprocess.run(
            [
                "/bin/sh",
                LAUNCHER.name,
                "--help"
            ],
            cwd=LAUNCHER.parent,
            env=self.environment,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("./bin/trace select", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_module_help(self):
        """Module help - Preserve the original usage on stdout"""
        result = self.run_trace("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, LEGACY_USAGE)
        self.assertEqual(result.stderr, "")

    def test_module_usage(self):
        """Module errors - Preserve the original usage on stderr"""
        result = self.run_trace("unknown", EXCLUDED, "output")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, LEGACY_USAGE)

    def test_module_from_tools(self):
        """Package imports - Run agents.trace from tools alone"""
        environment = self.environment.copy()
        del environment["PYTHONPATH"]

        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "agents.trace",
                "--help"
            ],
            cwd=ROOT / "tools",
            env=environment,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, LEGACY_USAGE)
        self.assertEqual(result.stderr, "")

    def test_usage(self):
        """Usage - Reject malformed commands without echoing paths"""
        for args in [
            (),
            ("select", EXCLUDED),
            ("unknown", EXCLUDED, "output"),
            ("--help", EXCLUDED),
        ]:
            with self.subTest(args=args):
                result = self.launch(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, LAUNCHER_USAGE)

    def test_selection(self):
        """Selection - Use the caller's Git and case-relative logs"""
        review = self.directory / "review files"
        review.mkdir()
        for source in (self.lead, self.source):
            source.rename(review / source.name)
        case = review / "case file.json"
        case.write_text(json.dumps(self.data))
        target = self.directory / "selected evidence.json"
        (self.directory / "tools.py").write_text("raise ImportError")

        result = self.launch(
            "select", case.relative_to(self.directory), target.name
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(target.read_bytes()), self.report)
        self.assertEqual(S_IMODE(target.stat().st_mode), 0o600)

    def test_render(self):
        """Rendering - Use retained evidence without Git or sources"""
        self.accepted()
        for source in (self.case, self.lead, self.source):
            source.unlink()
        (self.directory / "python3").symlink_to(sys.executable)
        self.environment["PATH"] = str(self.directory)
        tools = self.directory / "tools"
        tools.mkdir()
        (tools / "__init__.py").write_text("raise ImportError")
        (self.directory / "json.py").write_text("raise ImportError")
        target = self.directory / "private report.html"

        result = self.launch("render", self.output.name, target.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(S_IMODE(target.stat().st_mode), 0o600)
        self.assertIn("Count all parcels.", target.read_text())
        self.assertNotIn(EXCLUDED, target.read_text())

    def test_existing_file(self):
        """Retention - Protect the file and keep its path private"""
        self.accepted()
        original = self.source.read_bytes()

        result = self.launch("render", self.output.name, EXCLUDED)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Choose a new output file.", result.stderr)
        self.assertNotIn(EXCLUDED, result.stdout + result.stderr)
        self.assertEqual(self.source.read_bytes(), original)
