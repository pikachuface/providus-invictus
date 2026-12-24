"""Exercise the scenario controller with no sandbox or guest code."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


REPOSITORY = Path(__file__).resolve().parents[5]
TIMEOUT_SECONDS = 10
CONTROLLER = Path("tests/scenarios/tools/lab/lifetime.py")
SCENARIO = """\
import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

from execution.steps import Scenario
from tools.lab.execution.supervisor import Result
from .lifetime import run_guarded


class Synthetic(Scenario):
    def test_shutdown(self):
        def start_relay():
            marker, = Path("home").rglob("*.pending")
            record = marker.read_text()
            self.assertIn("Synthetic.test_shutdown", record)
            return Mock()

        evidence = Result(
            last="ready",
            reason="launcher lost",
            exit_code=0,
            disposal="confirmed",
            cleanup_error=CLEANUP_ERROR,
        )
        supervisor = Mock(returncode=0)
        data = json.dumps(asdict(evidence))
        supervisor.communicate.return_value = None, data
        start_supervisor = Mock(return_value=supervisor)
        drive = Mock(side_effect=KeyboardInterrupt("Relay lost"))

        run_guarded(self, start_relay, start_supervisor, drive)
"""


class GuardedLaunchTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.runner = self.root / "tools/test-runner"
        shutil.copytree(REPOSITORY / "tools/test-runner", self.runner)

        # Only the synthetic scenario is selectable in this checkout.
        for path in (
            CONTROLLER,
            "tools/lab/execution/lifetime.py",
            "tools/lab/execution/supervisor.py",
        ):
            destination = self.root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPOSITORY / path, destination)

        self.folder = self.root / CONTROLLER.parent
        settings = {
            "memory_mib": 1,
            "cases": {"Synthetic.test_shutdown": {}},
        }
        manifest = {"files": {"test_synthetic.py": settings}}
        destination = self.folder / "manifest.json"
        destination.write_text(json.dumps(manifest))

    def interrupt(self, cleanup_error):
        source = SCENARIO + f"\nCLEANUP_ERROR = {cleanup_error!r}\n"
        (self.folder / "test_synthetic.py").write_text(source)

        run = subprocess.run(
            [sys.executable, "-ISB", self.runner, "--scenarios"],
            cwd=self.root,
            env={"HOME": str(self.home)},
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
        self.assertNotEqual(0, run.returncode)
        self.assertIn("KeyboardInterrupt: Relay lost", run.stderr)
        return run

    def test_confirmed_interrupt_clears_the_reservation(self):
        self.interrupt("")

        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_unconfirmed_interrupt_keeps_the_reservation(self):
        run = self.interrupt("Worker still running")

        self.assertIn("Worker still running", run.stderr)
        markers = list(self.home.rglob("*.pending"))
        self.assertEqual(1, len(markers))
        record = markers[0].read_text()
        self.assertIn("Synthetic.test_shutdown", record)
