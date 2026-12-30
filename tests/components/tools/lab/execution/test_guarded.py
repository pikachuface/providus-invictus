"""Exercise the scenario controller with no sandbox or guest code."""

import json
import shutil
import subprocess
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from unittest.mock import Mock, call, patch

from execution import scheduler
from tests.components.tools.lab.execution.test_supervisor import (
    replace_once,
)
from tests.scenarios.tools.lab import lifetime as controller
from tools.lab.adapters import chr_image
from tools.lab.execution import lifetime
from tools.lab.execution.supervisor import (
    CONSOLE_SECONDS,
    RUN_SECONDS,
    Result,
)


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


class GrantTests(unittest.TestCase):
    def test_console_cannot_mix_with_other_launches(self):
        for options in (
            dict(console="chr"),
            dict(console=None),
            dict(console="authenticated", chr_boot=True),
            dict(console="identified", fault="swap"),
            dict(console="identified", stall=True),
            dict(console="authenticated", interrupt="ready"),
            dict(chr_boot=True, fault="extra-link"),
        ):
            scenario = Mock()

            with (
                self.subTest(options=options),
                patch.object(controller, "Child") as child,
                self.assertRaises(ValueError),
            ):
                controller.rehearse(scenario, **options)
            scenario.before_boot.assert_not_called()
            child.assert_not_called()

    def test_console_cannot_use_diskless_permission(self):
        scenario = Mock(guest_directory_identity=None)
        scenario.before_boot.return_value = None

        with (
            patch.object(controller, "Child") as child,
            self.assertRaisesRegex(RuntimeError, "CHR disk grant"),
        ):
            controller.rehearse(scenario, console="authenticated")
        child.assert_not_called()
        scenario.disposed.assert_called_once_with()

    def test_console_requires_timely_goal_and_expected_stop(self):
        for last, reason in (
            ("verified", "deadline"),
            ("identified", "deadline"),
            ("identified", "launcher lost"),
            ("authenticated", "stop"),
        ):
            result = Result(
                last=last, reason=reason, exit_code=0,
                disposal="confirmed",
            )

            with (
                self.subTest(last=last, reason=reason),
                patch.object(
                    controller, "run_guarded", return_value=result
                ) as run,
                self.assertRaisesRegex(RuntimeError, reason),
            ):
                controller.rehearse(Mock(), console="identified")
            self.assertEqual(
                run.call_args.kwargs["run_seconds"], CONSOLE_SECONDS
            )

    def test_both_drains_outlast_their_run_and_cleanup(self):
        self.assertGreater(
            scheduler.DISK_DRAIN_SECONDS,
            CONSOLE_SECONDS + lifetime.OVERHEAD_SECONDS,
        )
        self.assertGreater(
            scheduler.DRAIN_SECONDS,
            RUN_SECONDS + lifetime.OVERHEAD_SECONDS,
        )

    def test_require_opt_in_before_reserving_or_starting(self):
        scenario = Mock()
        scenario.require_scenarios.side_effect = unittest.SkipTest
        with (
            patch.object(controller, "Child") as child,
            self.assertRaises(unittest.SkipTest),
        ):
            controller.rehearse(scenario, chr_boot=True)

        scenario.before_boot.assert_not_called()
        scenario.disposed.assert_not_called()
        child.assert_not_called()

    def test_diskless_permission_cannot_start_chr(self):
        scenario = Mock(guest_directory_identity=None)
        scenario.before_boot.return_value = None
        with (
            patch.object(controller, "Child") as child,
            self.assertRaisesRegex(RuntimeError, "CHR disk grant"),
        ):
            controller.rehearse(scenario, chr_boot=True)

        scenario.before_boot.assert_called_once_with()
        child.assert_not_called()
        scenario.disposed.assert_called_once_with()

    def test_disk_grant_cannot_start_a_diskless_guest(self):
        scenario = Mock(guest_directory_identity=(17, 93))
        scenario.before_boot.return_value = Path("/grant")
        with (
            patch.object(controller.lifetime, "run") as run,
            self.assertRaisesRegex(RuntimeError, "diskless"),
        ):
            controller.rehearse(scenario, chr_boot=False)

        run.assert_not_called()
        scenario.disposed.assert_called_once_with()

    def test_missing_identity_refuses_chr_before_launch(self):
        scenario = Mock(guest_directory_identity=None)
        scenario.before_boot.return_value = Path("/grant")
        with (
            patch.object(controller.lifetime, "run") as run,
            self.assertRaisesRegex(RuntimeError, "CHR disk grant"),
        ):
            controller.rehearse(scenario, chr_boot=True)

        run.assert_not_called()
        scenario.disposed.assert_called_once_with()

    def test_missing_prompt_reports_the_confirmed_shutdown(self):
        result = Result(
            last="verified",
            reason="deadline",
            exit_code=0,
            disposal="confirmed",
        )
        message = (
            "CHR readiness failed.*Login prompt.*"
            "last=verified.*reason=deadline.*disposal=confirmed"
        )
        for interrupt in ("", "ready"):
            with (
                self.subTest(interrupt=interrupt),
                patch.object(
                    controller, "run_guarded", return_value=result
                ),
                self.assertRaisesRegex(RuntimeError, message),
            ):
                controller.rehearse(
                    Mock(), chr_boot=True, interrupt=interrupt
                )

    def test_ready_still_requires_evidence_of_the_relay_kill(self):
        result = Result(
            last="ready",
            reason="launcher lost",
            exit_code=0,
            disposal="confirmed",
        )
        with (
            patch.object(
                controller, "run_guarded", return_value=result
            ),
            self.assertRaisesRegex(RuntimeError, "Missing launcher"),
        ):
            controller.rehearse(
                Mock(), chr_boot=True, interrupt="ready"
            )


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        stack = ExitStack()
        self.addCleanup(stack.close)
        replace = stack.enter_context
        replace(patch.object(sys, "pycache_prefix", root))
        replace(patch.object(controller, "ROOT", root))
        replace(patch.object(controller.lifetime, "_guard", Lock()))
        # Only the supervisor, worker and substitutes exist here.
        lab = root / "tools/lab"
        for path in ("execution/supervisor.py", "adapters/worker.py"):
            destination = lab / path
            destination.parent.mkdir(parents=True)
            source = REPOSITORY / "tools/lab" / path
            shutil.copyfile(source, destination)
        adapters = lab / "adapters"
        (adapters / "chr_image.py").write_text("""\
from tempfile import TemporaryFile


def open_disk(directory, identity):
    assert str(directory) == "/grant"
    assert identity == (17, 93)
    return TemporaryFile()
""")
        self.scenario = Mock(guest_directory_identity=(17, 93))
        self.scenario.before_boot.return_value = Path("/grant")

    def test_missing_image_names_the_cause_and_releases_grant(self):
        root = controller.ROOT
        adapter = root / "tools/lab/adapters/chr_image.py"
        shutil.copyfile(chr_image.__file__, adapter)
        (root / chr_image.IMAGE.parent).mkdir(parents=True)
        grant = root / "runs/test"
        grant.mkdir(mode=0o700, parents=True)
        info = grant.stat()
        identity = (info.st_dev, info.st_ino)

        for options in (
            dict(chr_boot=True),
            dict(console="identified"),
        ):
            with self.subTest(options=options):
                scenario = Mock(guest_directory_identity=identity)
                scenario.before_boot.return_value = grant

                with self.assertRaises(RuntimeError) as error:
                    controller.rehearse(scenario, **options)
                message = str(error.exception)
                self.assertIn("FileNotFoundError:", message)
                self.assertIn(chr_image.IMAGE.name, message)
                self.assertIn("disposal='not started'", message)
                scenario.disposed.assert_called_once_with()

    def worker(self, proof, seconds=5):
        source = f"""\
import sys
print("creating", flush=True)
assert input() == "continue"
print("verified", flush=True)
assert input() == "boot"
{proof}
assert sys.stdin.read() == ""
print("closed")
"""
        setup = f"""\
supervisor.CONSOLE_SECONDS = {seconds}


def command(fault, *, disk_fd, console, mounts):
    assert not fault
    return [sys.executable, "-ISB", "-c", {source!r}, console]


supervisor._command = command
"""
        script = replace_once(
            controller.SUPERVISOR, "supervisor.reset_signals()", setup
        )
        return patch.object(controller, "SUPERVISOR", script)

    def test_repeated_boot_keeps_the_grant_and_blocks_retries(self):
        launcher = replace_once(
            controller.LAUNCHER,
            "os.write(1, line)",
            r'os.write(1, b"boot\n" if line == b"stop\n" else line)',
        )

        with (
            patch.object(controller, "LAUNCHER", launcher),
            self.worker("print(sys.argv[1], flush=True)"),
            self.assertRaises(RuntimeError) as error,
        ):
            controller.rehearse(self.scenario, console="identified")
        self.assertEqual(
            str(error.exception),
            "Disposal unconfirmed: Result(last='identified', "
            "reason='', exit_code=0, error='Unexpected launcher "
            "request', cleanup_error='', disposal='unconfirmed')",
        )
        self.scenario.disposed.assert_not_called()

        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            controller.lifetime.require_available()

    def test_deadline_reaches_caller_even_with_late_rejection(self):
        proof = """\
assert sys.stdin.read() == ""
print("console failed")
"""

        with (
            self.worker(proof, seconds=1),
            self.assertRaisesRegex(RuntimeError, "deadline"),
        ):
            controller.rehearse(self.scenario, console="identified")
        self.scenario.disposed.assert_called_once_with()

    def test_fresh_grant_for_each_console_goal(self):
        with self.worker("print(sys.argv[1], flush=True)"):
            result = controller.rehearse(
                self.scenario,
                console="authenticated",
                interrupt="authenticated",
            )
            self.assertEqual(result.last, "authenticated")
            self.assertEqual(result.reason, "launcher lost")
            self.assertEqual(result.disposal, "confirmed")

            result = controller.rehearse(
                self.scenario, console="identified"
            )
            self.assertEqual(result.last, "identified")
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.disposal, "confirmed")

        launch = [
            call.require_scenarios(),
            call.before_boot(),
            call.disposed(),
        ]
        self.assertEqual(self.scenario.method_calls, launch + launch)

    def wrong_marker(self, *, trailing_read=None):
        proof = f"""\
sys.path.insert(0, {str(REPOSITORY)!r})
from unittest.mock import patch
from tests.components.tools.lab.adapters import test_chr_console
from tools.lab.adapters import worker
from tools.lab.models.chr_interfaces import addresses

marker = test_chr_console.MARKER
steps = test_chr_console.login(b"fedcba9876543210")
dialogue = test_chr_console.Dialogue(
    steps, trailing_read={trailing_read!r}
)
dialogue.control = sys.stdin
dialogue.pending = worker.CHR_PROMPT
with patch.object(worker.select, "select", dialogue.select):
    worker.wait_for_chr(
        dialogue.guest, marker, addresses(marker), sys.argv[1]
    )
"""
        return self.worker(proof)

    def test_serial_eof_after_wrong_marker_keeps_grant(self):
        goal = "authenticated"

        with (
            self.wrong_marker(),
            self.assertRaisesRegex(
                RuntimeError, "console failed.*disposal=confirmed"
            ),
        ):
            controller.rehearse(self.scenario, console=goal)
        self.scenario.disposed.assert_called_once_with()

        self.scenario.disposed.reset_mock()

        with (
            self.wrong_marker(trailing_read=b""),
            self.assertRaisesRegex(RuntimeError, "unconfirmed"),
        ):
            controller.rehearse(self.scenario, console=goal)
        self.scenario.disposed.assert_not_called()

    def test_only_confirmed_console_failure_releases_grant(self):
        with (
            self.worker("print('console failed', flush=True)"),
            self.assertRaises(RuntimeError) as refused,
        ):
            controller.rehearse(self.scenario, console="identified")
        self.assertEqual(
            str(refused.exception),
            "Expected identified and stop. last=verified, "
            "reason=console failed, disposal=confirmed",
        )
        self.scenario.disposed.assert_called_once_with()

        self.scenario.disposed.reset_mock()

        with (
            self.worker("sys.exit('private text')"),
            self.assertRaises(RuntimeError) as error,
        ):
            controller.rehearse(self.scenario, console="identified")
        self.assertNotIn("private text", str(error.exception))
        self.assertIn("unconfirmed", str(error.exception))
        self.scenario.disposed.assert_not_called()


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
            "tools/lab/adapters/worker.py",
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

    def run_synthetic(self, source):
        (self.folder / "test_synthetic.py").write_text(source)

        return subprocess.run(
            [sys.executable, "-ISB", self.runner, "--scenarios"],
            cwd=self.root,
            env={"HOME": str(self.home)},
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )

    def interrupt(self, cleanup_error):
        source = SCENARIO + f"\nCLEANUP_ERROR = {cleanup_error!r}\n"
        run = self.run_synthetic(source)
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

    def test_image_refusal_releases_the_grant_for_retry(self):
        adapters = self.root / "tools/lab/adapters"
        (adapters / "chr_image.py").write_text("""\
from pathlib import Path


def open_disk(directory, identity):
    assert directory == Path("/synthetic root/runs/test")
    assert identity == (17, 93)
    raise ValueError("Invalid CHR image")
""")
        source = """\
from pathlib import Path

from execution.steps import Scenario
from .lifetime import rehearse


class Synthetic(Scenario):
    guest_directory_identity = (17, 93)

    def before_boot(self):
        super().before_boot()
        return Path("/synthetic root/runs/test")

    def test_shutdown(self):
        for attempt in ("first", "retry"):
            with self.subTest(attempt=attempt):
                with self.assertRaisesRegex(
                    RuntimeError, "Invalid CHR image.*not started"
                ):
                    rehearse(self, chr_boot=True)
"""
        run = self.run_synthetic(source)

        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertFalse(list(self.home.rglob("*.pending")))
