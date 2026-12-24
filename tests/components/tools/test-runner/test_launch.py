import json
import os
import py_compile
import shlex
import shutil
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from select import select
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from discovery.paths import REPOSITORY
from execution.guest_storage import visible_mount_id

# Purpose:
#   Exercise both modes in a disposable checkout. A broken or
#   accidentally imported suite must be visible to the caller.

PASSING_TEST = """\
import unittest

class ProjectTests(unittest.TestCase):
    def test_project(self):
        pass
"""

FAILING_TEST = """\
import unittest

class NetworkTests(unittest.TestCase):
    def test_gateway(self):
        self.fail("Simulated gateway failure")
"""

IMPORT_TRAP = 'raise RuntimeError("Simulated import failure")'
IMPORT_MARKER = 'from pathlib import Path\nPath("imported").touch()\n'
LAUNCHERS = ("bin/run-tests", "tests/run-tests.sh")

TIMEOUT_SECONDS = 10
COMPONENTS = Path("tests/components")
SELF_TESTS = COMPONENTS / "tools/test-runner"
LAB_SCENARIOS = Path("tests/scenarios/tools/lab")

GUARDED_TEST = """\
from pathlib import Path
from execution.steps import Scenario

class GuardedTests(Scenario):
    def test_start(self):
        self.require_scenarios()
        with self.step("Start synthetic lab"):
            Path("started").touch(exist_ok=False)
"""


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.outside = Path(temporary.name)
        # Synthetic project launches must never own real user locks.
        self.home = self.outside / "home"
        self.home.mkdir()
        self.project = self.outside / "owner's project"
        self.other_cache = self.outside / "other project"
        self.runner = self.project / "tools/test-runner"
        shutil.copytree(
            src=REPOSITORY / "tools/test-runner",
            dst=self.runner,
        )

        # No synthetic CLI depends on the workstation's capacity.
        self.simulate_capacity()
        self.report = self.project / ".cache/test-runner/overview.md"
        self.write(SELF_TESTS / "test_self.py", IMPORT_TRAP)

    def simulate_capacity(self, *readings, answer=None):
        probe = Path("execution/linux_capacity.py")
        original = REPOSITORY / "tools/test-runner" / probe
        source = original.read_text(encoding="utf-8")
        readings = readings or ((1024, 1024, 16),)
        source += f"\nreadings = {readings!r}\n"
        source += """
samples = iter(readings)

def probe(scratch, results):
    assert Path(scratch) == Path(".cache/test-runner")
    assert Path(results) == Path(".local/test-results")
    return Capacity(*next(samples, readings[-1]))
"""
        if answer is not None:
            source += f"""
import sys
from io import StringIO

sys.stdin = StringIO({answer!r})
sys.stdin.isatty = lambda: True
sys.stderr.isatty = lambda: True
"""
        self.write_file(self.runner / probe, source)

    def write(self, name, source):
        relative = Path(name)
        if (
            relative.is_relative_to(COMPONENTS)
            and relative.match("test_*.py")
        ):
            self.declare(relative, {})
        self.write_file(name, source)

    def write_scenario(self, name, source, case):
        self.declare(Path(name), {
            "memory_mib": 512,
            "cases": {case: {}},
        })
        self.write_file(name, source)

    def declare(self, test, settings):
        manifest = self.project / test.with_name("manifest.json")
        data = {"files": {}}
        if manifest.exists():
            data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"][test.name] = settings
        self.write_file(manifest, json.dumps(data))

    def write_file(self, name, source):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def run_tests(self, *arguments, timeout=None):
        command = [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            self.runner,
            *arguments,
        ]
        return subprocess.run(
            command,
            cwd=self.outside,
            env=os.environ | {
                "COLUMNS": "80",
                "HOME": str(self.home),
            },
            timeout=timeout,
            capture_output=True,
            encoding="utf-8",
        )

    def run_shell(self, *arguments, launcher="tests/run-tests.sh"):
        destination = self.project / launcher
        destination.parent.mkdir(exist_ok=True)
        shutil.copy(REPOSITORY / launcher, destination)

        environment = os.environ | {"HOME": str(self.home)}
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        environment["PYTHONPYCACHEPREFIX"] = str(self.other_cache)

        return subprocess.run(
            [destination, *arguments],
            cwd=self.outside,
            env=environment,
            capture_output=True,
            encoding="utf-8",
        )

    def start_other_checkout(self, *arguments):
        checkout = self.outside / "other checkout"
        shutil.copytree(self.project, checkout)
        runner = checkout / "tools/test-runner"
        process = subprocess.Popen(
            [sys.executable, "-B", runner, *arguments],
            cwd=checkout,
            env=os.environ | {"HOME": str(self.home)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop_runner, process)
        if "--scenarios" in arguments:
            # Worker output is replayed only after it has exited.
            self.wait_for_file(checkout / "ready")
            return process

        pipes = [process.stdout]
        readable, _, _ = select(pipes, [], [], TIMEOUT_SECONDS)
        self.assertTrue(readable, "Other CLI did not start")
        line = process.stdout.readline()
        if line != "ready\n":
            self.fail(process.communicate(timeout=TIMEOUT_SECONDS))
        return process

    def wait_for_file(self, path):
        deadline = monotonic() + TIMEOUT_SECONDS
        while not path.exists():
            self.assertLess(monotonic(), deadline, str(path))
            sleep(0.01)

    def stop_runner(self, process):
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=TIMEOUT_SECONDS)

    def test_lock_conflict_stops_imports_in_another_checkout(self):
        """Two CLIs - Reject overlap before importing any file"""
        path = COMPONENTS / "z/test_shared.py"
        pause = 'print("ready", flush=True)\ninput()\n'
        self.write(path, pause + PASSING_TEST)
        owner = self.start_other_checkout()
        self.write(
            COMPONENTS / "a/test_first.py",
            IMPORT_MARKER + PASSING_TEST,
        )
        self.write(path, PASSING_TEST)

        other = self.run_tests(timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, other.returncode, other.stderr)
        self.assertIn(str(path), other.stderr)
        self.assertIn(str(owner.pid), other.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse(self.report.exists())

        independent = self.run_shell(COMPONENTS / "a")
        self.assertEqual(
            0, independent.returncode, independent.stderr
        )
        self.assertTrue((self.project / "imported").exists())

        owner.communicate("\n", timeout=TIMEOUT_SECONDS)
        self.assertEqual(0, owner.returncode)
        retry = self.run_tests()
        self.assertEqual(0, retry.returncode, retry.stderr)

    def test_lock_race_keeps_pending_after_runner_death(self):
        """Runner death - Block even a different scenario case"""
        path = LAB_SCENARIOS / "test_lab.py"
        source = GUARDED_TEST + """
        import os
        import time

        self.before_boot()
        owner = os.getppid()
        Path("ready").touch()
        deadline = time.monotonic() + 10
        while os.getppid() == owner:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        Path("orphaned").touch()
"""
        self.write_scenario(path, source, "GuardedTests.test_start")
        owner = self.start_other_checkout("--scenarios")
        self.write_scenario(
            path,
            IMPORT_MARKER + PASSING_TEST,
            "ProjectTests.test_project",
        )

        other = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, other.returncode, other.stderr)
        self.assertIn("scheduler", other.stderr)
        self.assertIn(str(owner.pid), other.stderr)
        self.assertFalse((self.project / "imported").exists())

        self.stop_runner(owner)
        self.wait_for_file(self.outside / "other checkout/orphaned")
        retry = self.run_shell("--scenarios")
        self.assertEqual(1, retry.returncode, retry.stderr)
        self.assertIn("cleanup unconfirmed", retry.stderr)
        self.assertIn("GuardedTests.test_start", retry.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse(self.report.exists())

    def test_lock_covers_each_launch_of_the_same_scenario(self):
        """Repeat boot - Each grant lasts through disposal"""
        source = GUARDED_TEST + """
        home = Path.home()
        for attempt in ("first", "second"):
            self.before_boot()
            marker, = home.rglob("*.pending")
            owner = marker.read_text()
            self.assertIn("GuardedTests.test_start", owner)
            self.disposed()
            # The reservation lasts until the worker exits cleanly.
            self.assertTrue(marker.exists(), attempt)
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_repeat.py",
            source,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_lock_preserves_interrupt_after_confirmed_disposal(self):
        """Interruption - Keep the original error after disposal"""
        source = """
from execution.steps import Scenario

class Synthetic(Scenario):
    def test_launch(self):
        self.before_boot()
        try:
            raise KeyboardInterrupt("Interrupted during launch")
        finally:
            self.disposed()
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_interrupt.py",
            source,
            "Synthetic.test_launch",
        )

        run = self.run_tests("--scenarios")
        self.assertNotEqual(0, run.returncode)
        self.assertIn("Interrupted during launch", run.stderr)
        self.assertNotIn("Unknown test outcome", run.stderr)
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_lock_missing_disposal_stops_later_scenarios(self):
        """Unconfirmed disposal - Fail the case and stop dispatch"""
        first = LAB_SCENARIOS / "test_early.py"
        self.write_scenario(
            first,
            GUARDED_TEST + """
        self.before_boot()
        Path("launched").touch()
""",
            "GuardedTests.test_start",
        )
        self.write_scenario(
            LAB_SCENARIOS / "test_later.py",
            GUARDED_TEST.replace("started", "independent") + """
        import time
        deadline = time.monotonic() + 5
        while not Path("launched").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        self.before_boot()
        Path("later").touch()
        self.disposed()
""",
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("cleanup unconfirmed", run.stderr)
        self.assertTrue((self.project / "launched").exists())
        self.assertFalse((self.project / "later").exists())
        self.assertIn("test_early.py  ERROR", run.stdout)

    def test_lock_abandoned_scenarios_release_loaded_fixtures(self):
        """Unconfirmed disposal - Unwind fixtures without setup"""
        source = """
from execution.steps import Scenario

import time
from pathlib import Path

class Lab(Scenario):
    def test_a(self):
        self.before_boot()
        Path("granted").touch()
        deadline = time.monotonic() + 5
        while not Path("fixture").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        self.skipTest("Lost evidence")
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_a.py", source, "Lab.test_a"
        )
        later = """
import time
import unittest
from pathlib import Path

def load_tests(loader, tests, pattern):
    # Load a fixture while the other worker still owns the lab.
    deadline = time.monotonic() + 5
    while not Path("granted").exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Missing grant")
        time.sleep(0.01)
    temp = Path("fixture")
    temp.touch(exist_ok=False)
    unittest.addModuleCleanup(Path("cleaned").touch)
    unittest.addModuleCleanup(temp.unlink)
    unittest.addModuleCleanup(temp.read_bytes)
    return tests

def setUpModule():
    Path("setup").touch()

class Lab(unittest.TestCase):
    def test_c(self):
        Path("started").touch()
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_c.py", later, "Lab.test_c"
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("Lost evidence", run.stdout)
        self.assertFalse((self.project / "setup").exists())
        self.assertFalse((self.project / "started").exists())
        self.assertFalse((self.project / "fixture").exists())
        self.assertTrue((self.project / "cleaned").exists())
        self.assertIn("test_c.py  BLOCKED", run.stdout)
        marker, = self.home.rglob("*.pending")
        self.assertIn("Lab.test_a", marker.read_text())

    def test_lock_reports_all_cases_blocked_by_disposal(self):
        """Same and later files - Show each unstarted case once"""
        # Each worker fits alone. The later file must stay queued.
        self.simulate_capacity((512, 10, 1))
        path = LAB_SCENARIOS / "test_a.py"
        source = """
import unittest
from pathlib import Path
from execution.steps import Scenario

class Earlier(Scenario):
    @classmethod
    def setUpClass(cls):
        raise unittest.SkipTest("Earlier prerequisite missing")

    def test_one(self):
        Path("started").touch()

class Lab(Scenario):
    def test_a(self):
        self.before_boot()
        self.skipTest("Lost evidence")

    def test_b(self):
        Path("started").touch()
"""
        self.write_file(path, source)
        self.declare(path, {
            "memory_mib": 1,
            "cases": {
                "Earlier.test_one": {},
                "Lab.test_a": {},
                "Lab.test_b": {},
            },
        })
        self.write_scenario(
            LAB_SCENARIOS / "test_c.py",
            GUARDED_TEST.replace("test_start", "test_c"),
            "GuardedTests.test_c",
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertRegex(run.stderr, r"Total: +1\n")
        self.assertFalse((self.project / "started").exists())
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stdout, report):
            with self.subTest(markdown=output == report):
                self.assertEqual(1, output.count("Lab.test_a"))
                text = " ".join(output.split())
                self.assertIn("Earlier prerequisite missing", text)
                for case in ("Earlier.test_one", "Lab.test_b"):
                    self.assertEqual(1, output.count(case))
                    self.assertIn(f"{case} BLOCKED", text)
                self.assertEqual(2, text.count("Case did not start"))
                self.assertEqual(1, text.count("GuardedTests.test_c"))
                self.assertRegex(
                    output,
                    r"GuardedTests\.test_c +BLOCKED\n"
                    r".*Previous cleanup unconfirmed",
                )

    def test_verify_checks_all_trees_without_imports_or_reports(self):
        """Verification - Reports all gaps and checks the repair"""
        self.write("tests/__init__.py", IMPORT_MARKER)
        self.write(
            "tools/test-runner/execution/project.py", IMPORT_TRAP
        )
        missing = COMPONENTS / "test_removed.py"
        added = COMPONENTS / "test_added.py"
        scenario = LAB_SCENARIOS / "test_lab.py"
        self.declare(missing, {})
        self.write_file(added, IMPORT_MARKER)
        self.write_file(SELF_TESTS / "test_extra.py", IMPORT_MARKER)
        self.write_scenario(
            scenario,
            IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_missing",
        )
        previous = b"Last project report\n"
        self.report.parent.mkdir(parents=True)
        self.report.write_bytes(previous)

        run = self.run_tests("--verify")
        self.assertEqual(1, run.returncode, run.stderr)
        for problem in (
            missing.name,
            added.name,
            "test_extra.py",
            "GuardedTests.test_missing",
            "GuardedTests.test_start",
        ):
            self.assertIn(problem, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertEqual(previous, self.report.read_bytes())

        (self.project / added).rename(self.project / missing)
        self.declare(SELF_TESTS / "test_extra.py", {})
        self.write_scenario(
            scenario,
            IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )
        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                run = self.run_shell("--verify", launcher=launcher)
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertIn("Verified", run.stdout)
                self.assertFalse(any(self.home.iterdir()))
                self.assertFalse((self.project / "imported").exists())
                self.assertEqual(previous, self.report.read_bytes())

    def test_manifest_errors_stop_selected_suites_before_import(self):
        """Manifest errors - Block imports only in the chosen mode"""
        self.write(COMPONENTS / "test_ready.py", IMPORT_MARKER)
        self.write_file(COMPONENTS / "b/test_extra.py", IMPORT_TRAP)
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)

        run = self.run_tests()
        self.assertEqual(1, run.returncode)
        self.assertIn("test_extra.py", run.stderr)
        self.assertFalse((self.project / "imported").exists())

        own = self.run_tests("--self-test")
        self.assertEqual(0, own.returncode, own.stderr)
        self.assertRegex(own.stderr, r"Total: +1\n")

        self.write_file(SELF_TESTS / "test_extra.py", IMPORT_MARKER)
        own = self.run_tests("--self-test")
        self.assertEqual(1, own.returncode)
        self.assertIn("test_extra.py", own.stderr)
        self.assertFalse((self.project / "imported").exists())

    def test_checks_scenarios_before_and_after_import(self):
        """Scenarios - Reject undeclared and substituted cases"""
        test = LAB_SCENARIOS / "test_lab.py"
        self.write_scenario(
            test,
            IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_missing",
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertIn("GuardedTests.test_missing", run.stderr)
        self.assertFalse((self.project / "imported").exists())

        duplicate = """
import unittest

def load_tests(loader, tests, pattern):
    fixture = Path("fixture")
    fixture.touch(exist_ok=False)
    unittest.addModuleCleanup(fixture.unlink)
    tests.addTest(GuardedTests("test_start"))
    return tests
"""
        self.write_scenario(
            test,
            GUARDED_TEST + duplicate,
            "GuardedTests.test_start",
        )
        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertIn("test_lab.py  ERROR", run.stdout)
        self.assertIn("duplicate scenario", run.stdout)
        self.assertFalse((self.project / "started").exists())
        self.assertFalse((self.project / "fixture").exists())

    def test_shell_help_and_usage(self):
        """Shell help - Names the command without running tests"""
        self.write(COMPONENTS / "test_trap.py", IMPORT_TRAP)

        for launcher in LAUNCHERS:
            command = shlex.quote(str(self.project / launcher))
            usage = f"usage: {command}"
            for flag in ("-h", "--help"):
                with self.subTest(launcher=launcher, flag=flag):
                    run = self.run_shell(flag, launcher=launcher)
                    self.assertEqual(0, run.returncode, run.stderr)
                    self.assertIn(usage, run.stdout)
                    self.assertFalse(self.report.exists())

            with self.subTest(launcher=launcher):
                run = self.run_shell("--unknown", launcher=launcher)
                self.assertEqual(2, run.returncode)
                self.assertIn(usage, run.stderr)
                self.assertFalse(self.report.exists())

    def test_shell_empty_selection(self):
        """Empty project - Quotes the invoked command and manual"""
        manual = shlex.quote(str(self.runner / "shell/run-tests.1"))

        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                run = self.run_shell(launcher=launcher)
                self.assertEqual(1, run.returncode, run.stderr)
                command = shlex.quote(str(self.project / launcher))
                self.assertIn(f"{command} --help", run.stdout)
                self.assertIn(f"{command} --self-test", run.stdout)
                self.assertIn(f"man {manual}", run.stdout)

    def test_shell_passes_selected_directories(self):
        """External call - Keeps both paths and failure status"""
        self.write(
            COMPONENTS / "home lab/test_ports.py",
            PASSING_TEST,
        )
        self.write(COMPONENTS / "site/test_route.py", FAILING_TEST)
        self.write(COMPONENTS / "other/test_trap.py", IMPORT_TRAP)

        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                run = self.run_shell(
                    COMPONENTS / "home lab",
                    COMPONENTS / "site",
                    launcher=launcher,
                )
                self.assertEqual(1, run.returncode, run.stderr)
                self.assertIn("test_ports.py  PASS", run.stdout)
                self.assertIn("Simulated gateway failure", run.stdout)
                self.assertNotIn("test_trap.py", run.stdout)

    def test_shell_scopes_bytecode_to_this_checkout(self):
        """Shell launcher - Keeps bytecode in this checkout"""
        probe = """\
import os
import sys
from pathlib import Path

Path("cache-root").write_text(os.environ["PYTHONPYCACHEPREFIX"])
Path("test-cache").write_text(sys.pycache_prefix)
"""
        self.write(COMPONENTS / "test_cache.py", probe + PASSING_TEST)

        run = self.run_shell()

        self.assertEqual(0, run.returncode, run.stderr)
        root = self.project / ".cache/python"
        observed = (self.project / "cache-root").read_text()
        self.assertEqual(str(root), observed)
        self.assertTrue(any(root.rglob("*.pyc")))
        self.assertFalse(self.other_cache.exists())

        temporary = Path((self.project / "test-cache").read_text())
        self.assertEqual(root, temporary.parent)
        self.assertFalse(temporary.exists())
        self.assertFalse(any(self.project.rglob("__pycache__")))

    def test_self_tests_run_without_a_writable_cache(self):
        """Blocked cache - Runs self-tests without bytecode writes"""
        self.write(".cache", "Occupied")
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)

        run = self.run_shell("--self-test")

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertRegex(run.stderr, r"Total: +1\n")
        self.assertFalse(self.other_cache.exists())
        self.assertFalse(any(self.project.rglob("*.pyc")))

    def test_default_skips_runner_and_fixtures(self):
        """Default run - Skips self-tests and fixtures"""
        self.write(
            COMPONENTS / "home/open-tofu/test_vlan.py",
            PASSING_TEST,
        )
        self.write(
            COMPONENTS / "home/simulation/test_trap.py",
            IMPORT_TRAP,
        )

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("Component tests", run.stderr)
        self.assertIn("home/open-tofu - Project", run.stderr)
        self.assertIn("test_vlan.py  PASS", run.stdout)
        self.assertNotIn("test-runner", run.stdout)
        self.assertNotIn("test_trap.py", run.stdout)

    def test_only_the_scenario_root_is_reserved(self):
        """Ordinary runs - Never import the scenario tree"""
        self.write("tests/scenarios/__init__.py", IMPORT_TRAP)
        self.write(LAB_SCENARIOS / "test_trap.py", IMPORT_TRAP)
        self.write(
            COMPONENTS / "docs/scenarios/test_docs.py",
            PASSING_TEST,
        )

        with patch.dict(os.environ, SCENARIOS="1"):
            run = self.run_tests()
        self.assertEqual(0, run.returncode, run.stdout)
        self.assertIn("test_docs.py  PASS", run.stdout)

        for directory in ("tests/scenarios", LAB_SCENARIOS):
            with self.subTest(directory=directory):
                run = self.run_tests(directory)
                self.assertEqual(1, run.returncode)
                self.assertIn("ZERO TESTS", run.stdout)
                self.assertNotIn("Simulated import", run.stdout)

    def test_scenario_aliases_do_not_enable_imports(self):
        """Directory and file aliases - Stay out of project runs"""
        self.write(LAB_SCENARIOS / "test_trap.py", IMPORT_TRAP)
        self.write(COMPONENTS / "home/test_ready.py", PASSING_TEST)
        lab = self.project / LAB_SCENARIOS
        home = self.project / COMPONENTS / "home"
        alias = home / "alias"
        try:
            alias.symlink_to(lab, target_is_directory=True)
            os.link(lab / "test_trap.py", home / "test_alias.py")
        except OSError as error:
            self.skipTest(str(error))

        for arguments in ([], [COMPONENTS / "home"]):
            with self.subTest(arguments=arguments):
                run = self.run_tests(*arguments)
                self.assertEqual(0, run.returncode, run.stdout)
                self.assertRegex(run.stderr, r"Total: +1\n")

        mixed = self.run_tests(COMPONENTS / "home", alias)
        self.assertEqual(2, mixed.returncode)
        self.assertIn(str(alias), mixed.stderr)
        self.assertNotIn("Simulated import", mixed.stdout)

    def test_hard_linked_scenario_package_is_never_imported(self):
        """Package setup - Rejects an alias before import"""
        self.write("tests/scenarios/__init__.py", IMPORT_TRAP)
        self.write(
            COMPONENTS / "home/sub/test_ready.py",
            PASSING_TEST,
        )
        try:
            os.link(
                self.project / "tests/scenarios/__init__.py",
                self.project / COMPONENTS / "home/__init__.py",
            )
        except OSError as error:
            self.skipTest(str(error))

        run = self.run_tests(COMPONENTS / "home/sub")
        self.assertEqual(1, run.returncode)
        output = " ".join(run.stdout.split())
        self.assertIn("use a local package file", output)
        self.assertNotIn("Simulated import", run.stdout)

    def test_scenario_opt_in_rejects_a_redirected_root(self):
        """Linked scenarios - Never grant opt-in to another tree"""
        self.write(COMPONENTS / "home/test_trap.py", IMPORT_TRAP)
        alias = self.project / "tests/scenarios"
        try:
            alias.symlink_to(
                "components/home", target_is_directory=True
            )
        except OSError as error:
            self.skipTest(str(error))

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertIn("tests/scenarios/", run.stdout)
        self.assertNotIn("Simulated import", run.stdout)

    def test_scenario_cannot_shadow_a_selected_module(self):
        """Package alias - Rejects a package hiding a test file"""
        self.write("tests/scenarios/__init__.py", IMPORT_TRAP)
        self.write(COMPONENTS / "test_ready.py", PASSING_TEST)
        alias = self.project / COMPONENTS / "test_ready"
        try:
            alias.symlink_to(
                "../scenarios", target_is_directory=True
            )
        except OSError as error:
            self.skipTest(str(error))

        run = self.run_tests()
        self.assertEqual(1, run.returncode)
        self.assertIn("test_ready.py", run.stdout)
        self.assertNotIn("Simulated import", run.stdout)

    def test_only_scenarios_run_after_opt_in(self):
        """Scenario mode - Both launchers run each case once"""
        self.write(COMPONENTS / "home/test_trap.py", IMPORT_TRAP)
        self.write_scenario(
            LAB_SCENARIOS / "test_lab.py",
            GUARDED_TEST,
            "GuardedTests.test_start",
        )
        self.write("tests/scenarios/expected/test_x.py", IMPORT_TRAP)
        started = self.project / "started"

        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                run = self.run_shell("--scenarios", launcher=launcher)
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertRegex(run.stderr, r"Total: +1\n")
                self.assertIn("Scenario tests", run.stderr)
                self.assertIn("tools/lab - Start", run.stderr)
                self.assertTrue(started.exists())
                started.unlink()
                report = self.report.read_text(encoding="utf-8")
                self.assertIn("Start synthetic lab", report)
                self.assertIn("test_lab.py  PASS", run.stdout)

        self.write_scenario(
            "tests/scenarios/test_fail.py",
            FAILING_TEST,
            "NetworkTests.test_gateway",
        )
        run = self.run_shell("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertRegex(run.stderr, r"Total: +2\n")
        report = self.report.read_text(encoding="utf-8")
        self.assertEqual(1, report.count("Simulated gateway failure"))

    def test_scoped_scenarios_run_only_selected_cases_once(self):
        """Both launchers - Honour overlapping scenario paths"""
        first = LAB_SCENARIOS / "cold start"
        second = Path("tests/scenarios/network")
        self.write_scenario(
            first / "test_start.py",
            GUARDED_TEST,
            "GuardedTests.test_start",
        )
        self.write_scenario(
            second / "test_project.py",
            PASSING_TEST,
            "ProjectTests.test_project",
        )
        self.write("tests/scenarios/test_outside.py", IMPORT_TRAP)
        self.write(LAB_SCENARIOS / "expected/test_x.py", IMPORT_TRAP)
        self.write(COMPONENTS / "test_trap.py", IMPORT_TRAP)

        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                run = self.run_shell(
                    "--scenarios",
                    first,
                    LAB_SCENARIOS,
                    self.project / second,
                    second,
                    launcher=launcher,
                )
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertRegex(run.stderr, r"Total: +2\n")
                title = "tools/lab/cold start - Start"
                self.assertIn(title, run.stderr)
                self.assertIn("test_start.py  PASS", run.stdout)
                self.assertIn("test_project.py  PASS", run.stdout)
                self.assertNotIn("test_outside", run.stdout)
                (self.project / "started").unlink()

    def test_empty_scenario_selection_names_requested_paths(self):
        """Empty scenario scope - Never falls back to all scenarios"""
        self.write_scenario(
            LAB_SCENARIOS / "test_start.py",
            IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )
        empty = LAB_SCENARIOS / "empty"
        (self.project / empty).mkdir()
        fixture = LAB_SCENARIOS / "Simulation"
        self.write(fixture / "test_trap.py", IMPORT_TRAP)

        run = self.run_tests("--scenarios", empty, fixture)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("ZERO TESTS", run.stdout)
        report = self.report.read_text("utf-8")
        for path in (empty, fixture):
            self.assertIn(str(path), run.stdout)
            self.assertIn(str(path), report)
        self.assertIn("NO TESTS", report)
        self.assertFalse((self.project / "imported").exists())

    def test_invalid_scenario_paths_block_the_whole_selection(self):
        """Invalid paths - Name each rejection before any import"""
        scenario = LAB_SCENARIOS / "test_start.py"
        self.write_scenario(
            scenario,
            IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )
        invalid = [
            "tests/",
            COMPONENTS,
            SELF_TESTS,
            LAB_SCENARIOS / "missing",
            scenario,
        ]

        run = self.run_tests("--scenarios", LAB_SCENARIOS, *invalid)
        self.assertEqual(2, run.returncode)
        for path in invalid:
            self.assertIn(str(path), run.stderr)
        self.assertIn("tests/scenarios/", run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse(self.report.exists())

        empty = self.run_tests("--scenarios", "")
        self.assertEqual(2, empty.returncode)
        self.assertIn("tests/scenarios/", empty.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse(self.report.exists())

    def test_redirect_cannot_expand_a_scenario_selection(self):
        """Linked directory - Cannot grant access to more scenarios"""
        self.write_scenario(
            LAB_SCENARIOS / "test_start.py",
            IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )
        alias = LAB_SCENARIOS / "alias"
        root = self.project / "tests/scenarios"
        link = self.project / alias
        link.symlink_to(root, target_is_directory=True)

        for path in (alias, alias / "tools", LAB_SCENARIOS / ".."):
            with self.subTest(path=path):
                run = self.run_tests("--scenarios", path)
                self.assertEqual(2, run.returncode, run.stderr)
                self.assertIn(str(path), run.stderr)
                self.assertFalse((self.project / "imported").exists())
                self.assertFalse(self.report.exists())

    def test_mixed_ordinary_paths_fail_before_import(self):
        """Mixed suites - Reject either order before any import"""
        docs = COMPONENTS / "docs"
        source = IMPORT_MARKER + PASSING_TEST
        self.write(docs / "test_notes.py", source)
        self.write(LAB_SCENARIOS / "test_trap.py", IMPORT_TRAP)

        for paths in (
            (docs, LAB_SCENARIOS),
            (LAB_SCENARIOS, docs),
            ("tests/", LAB_SCENARIOS),
            (SELF_TESTS, LAB_SCENARIOS, docs),
        ):
            with self.subTest(paths=paths):
                run = self.run_tests(*paths)
                self.assertEqual(2, run.returncode, run.stderr)
                for path in paths:
                    self.assertIn(str(path), run.stderr)
                self.assertIn("--scenarios", run.stderr)
                self.assertFalse((self.project / "imported").exists())
                self.assertFalse(self.report.exists())

    def test_missing_prerequisite_fails_an_opted_in_run(self):
        """Missing prerequisite - Reports an execution error"""
        source = GUARDED_TEST + '            raise OSError("Absent")'
        self.write_scenario(
            LAB_SCENARIOS / "test_lab.py",
            source,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", LAB_SCENARIOS)
        self.assertEqual(1, run.returncode)
        report = self.report.read_text(encoding="utf-8")
        self.assertIn("OSError: Absent", report)
        self.assertIn("ERROR", report)

    def test_skipped_scenario_is_an_error(self):
        """Skipped scenario - Fails the step and the run"""
        source = GUARDED_TEST + '            self.skipTest("Absent")'
        self.write_scenario(
            "tests/scenarios/test_lab.py",
            source,
            "GuardedTests.test_start",
        )
        self.write_scenario(
            "tests/scenarios/test_ready.py",
            PASSING_TEST,
            "ProjectTests.test_project",
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertRegex(run.stderr, r"Errors: +1\n")
        self.assertRegex(run.stderr, r"Skipped: +0\n")
        report = self.report.read_text(encoding="utf-8")
        self.assertIn("Absent", report)
        self.assertIn("test_ready.py  PASS", run.stdout)
        self.assertIn("Start synthetic lab  ERROR", run.stdout)
        data = self.capacity_history()
        self.assertEqual("ERROR", data["outcome"])
        self.assertEqual([], data["user_skips"])

    def test_skipped_scenario_module_is_an_error(self):
        """Skipped module - A passing sibling cannot hide it"""
        source = 'import unittest\nraise unittest.SkipTest("Absent")'
        self.write_scenario(
            "tests/scenarios/test_lab.py",
            source + "\n" + PASSING_TEST,
            "ProjectTests.test_project",
        )
        self.write_scenario(
            "tests/scenarios/test_ready.py",
            PASSING_TEST,
            "ProjectTests.test_project",
        )

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertIn("test_lab.py  ERROR", run.stdout)
        self.assertIn("test_ready.py  PASS", run.stdout)
        self.assertIn("Absent", self.report.read_text("utf-8"))
        self.assertRegex(run.stderr, r"Errors outside tests: +1\n")

    def test_hard_linked_scenarios_are_rejected_before_import(self):
        """Two names for one scenario - Neither gets imported"""
        source = 'from pathlib import Path\n'
        source += 'Path("imported").touch()\n'
        source += PASSING_TEST
        self.write(LAB_SCENARIOS / "test_lab.py", source)
        scenarios = self.project / "tests/scenarios"
        try:
            os.link(
                scenarios / "tools/lab/test_lab.py",
                scenarios / "test_alias.py",
            )
        except OSError as error:
            self.skipTest(str(error))

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertIn("test_lab.py  ERROR", run.stdout)
        self.assertIn("test_alias.py  ERROR", run.stdout)
        self.assertIn("hard link", self.report.read_text("utf-8"))

    def test_sibling_cannot_import_a_hard_linked_scenario(self):
        """Package setup - Rejects a scenario under a second name"""
        marker = 'from pathlib import Path\nPath("imported").touch()'
        self.write(LAB_SCENARIOS / "test_check.py", marker)
        self.write(LAB_SCENARIOS / "test_ready.py", PASSING_TEST)
        folder = self.project / LAB_SCENARIOS
        try:
            os.link(folder / "test_check.py", folder / "__init__.py")
        except OSError as error:
            self.skipTest(str(error))

        run = self.run_tests("--scenarios")
        self.assertEqual(1, run.returncode)
        self.assertFalse((self.project / "imported").exists())
        self.assertIn("test_ready.py  ERROR", run.stdout)
        self.assertIn("__init__.py", run.stdout)

    def test_scenario_mode_never_falls_back_to_project_tests(self):
        """Missing or empty scenarios - Fails and names the root"""
        self.write(COMPONENTS / "home/test_trap.py", IMPORT_TRAP)

        missing = self.run_tests("--scenarios")
        self.assertEqual(1, missing.returncode)
        output = missing.stdout + missing.stderr
        self.assertIn("tests/scenarios", output)
        self.assertNotIn("Simulated import", missing.stdout)

        (self.project / "tests/scenarios").mkdir()
        empty = self.run_tests("--scenarios")
        self.assertEqual(1, empty.returncode)
        self.assertIn("ZERO TESTS", empty.stdout)
        self.assertIn("tests/scenarios/", empty.stdout)
        self.assertIn("NO TESTS", self.report.read_text("utf-8"))

    def test_scenario_guard_in_ordinary_and_self_test_runs(self):
        """Guard - Only the scenario result grants permission"""
        self.write(COMPONENTS / "home/test_lab.py", GUARDED_TEST)
        self.write(SELF_TESTS / "test_self.py", GUARDED_TEST)

        for arguments in ([], ["--self-test"]):
            with self.subTest(arguments=arguments):
                run = self.run_tests(*arguments)
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertIn("SKIP", run.stderr)
                self.assertFalse((self.project / "started").exists())

    def test_installed_tests_cannot_shadow_local_suites(self):
        """Conflicting package - Loads local tests in both modes"""
        package = self.outside / "tests"
        package.mkdir()
        (package / "__init__.py").write_text(IMPORT_TRAP, "utf-8")
        self.write(COMPONENTS / "home/helper.py", "port = 22\n")
        self.write(
            COMPONENTS / "home/test_router.py",
            "from .helper import port\n" + PASSING_TEST,
        )
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)

        with patch.dict(os.environ, PYTHONPATH=str(self.outside)):
            project = self.run_tests()
            self.assertEqual(0, project.returncode, project.stderr)
            self.assertIn("test_router.py  PASS", project.stdout)

            runner = self.run_tests("--self-test")
            self.assertEqual(0, runner.returncode, runner.stderr)
            self.assertRegex(runner.stderr, r"Total: +1\n")

    def test_local_package_setup_runs_during_import(self):
        """Local package setup - Reports import failures"""
        self.write("tests/__init__.py", IMPORT_TRAP)
        self.write(COMPONENTS / "home/test_router.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("Simulated import failure", run.stdout)
        self.assertNotIn("test_router.py  PASS", run.stdout)

    def test_local_suites_can_read_fixtures(self):
        """Package resources - Loads the local fixture"""
        # Python 3.9 needs a regular package for resource loading.
        if sys.version_info < (3, 10):
            self.write("tests/__init__.py", "")
        self.write(COMPONENTS / "expected/port.txt", "22")
        source = """\
from importlib.resources import files

components = files("tests").joinpath("components")
port = components.joinpath("expected").joinpath("port.txt")
if port.read_text(encoding="utf-8") != "22":
    raise ValueError("Wrong port")
"""
        self.write(
            COMPONENTS / "test_ports.py",
            source + PASSING_TEST,
        )

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("test_ports.py  PASS", run.stdout)

    def test_explicit_self_test_directory_is_skipped(self):
        """Self-test directory - Stays out of project runs"""
        self.write(COMPONENTS / "docs/test_notes.py", PASSING_TEST)
        self.write(LAB_SCENARIOS / "test_trap.py", IMPORT_TRAP)

        run = self.run_tests(
            SELF_TESTS,
            COMPONENTS / "docs",
        )

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("test_notes.py  PASS", run.stdout)
        self.assertNotIn("test_self.py", run.stdout)
        self.assertNotIn("test_trap.py", run.stdout)

        excluded = self.run_tests(SELF_TESTS)
        self.assertEqual(1, excluded.returncode)
        self.assertIn("ZERO TESTS", excluded.stdout)
        self.assertNotIn("Simulated import", excluded.stdout)

    def test_no_project_tests_cannot_pass_on_self_tests(self):
        """Empty project - Cannot pass on self-tests"""
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("ZERO TESTS were found under:", run.stdout)
        self.assertIn("tests/components/", run.stdout)
        self.assertIn("--self-test", run.stdout)
        self.assertNotIn("test_self.py", run.stdout)

    def test_preview_uses_no_suites_or_reports(self):
        """Mock mode - Preserves the last project report"""
        self.write(COMPONENTS / "home/test_trap.py", IMPORT_TRAP)
        self.write(
            "tools/test-runner/execution/project.py", IMPORT_TRAP
        )
        previous = b"Last project report\n"
        self.report.parent.mkdir(parents=True)
        self.report.write_bytes(previous)

        run = self.run_tests("--mock-test")

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual(previous, self.report.read_bytes())
        self.assertNotIn("Simulated import failure", run.stdout)
        self.assertIn("MOCK", run.stdout)
        self.assertIn("ZERO TESTS", run.stdout)
        self.assertIn("TEST RESULTS", run.stdout)
        self.assertNotIn("\033", run.stdout)
        for status in ("OK", "FAIL", "ERROR", "BLOCKED", "SKIP"):
            self.assertIn(f"[{status}]", run.stdout)

    def test_project_counts_cases_once_before_running(self):
        """Two files - Counts test cases across both suites"""
        source = """\
from execution.steps import Scenario

class ReportTests(Scenario):
    def test_report(self):
        '''Missing report - Identifies the file'''
        with self.step("Read the expected path"):
            self.assertTrue(True)

    def test_error(self):
        read = self.step("Open saved report")
        verify = self.step("Verify report contents")
        with read:
            raise PermissionError("Cannot open saved report")
        with verify:
            self.fail("Unreachable")
"""
        self.write(
            COMPONENTS / "tools/agents/trace/test_report.py",
            source,
        )
        self.write(COMPONENTS / "second/test_access.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertNotIn("\033", run.stderr)
        for count in ("1/3", "2/3", "3/3"):
            self.assertEqual(1, run.stderr.count(count), run.stderr)
        title = (
            "tools/agents/trace - Missing report - "
            "Identifies the file"
        )
        self.assertIn(title, run.stderr)
        step = r"Read the expected path +\[OK\]"
        self.assertRegex(run.stderr, step)
        self.assertIn("TEST RESULTS", run.stderr)
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stderr, report):
            self.assertIn("Open saved report", output)
            self.assertIn("PermissionError", output)
            self.assertIn("Verify report contents", output)
            self.assertIn("BLOCKED", output)
            self.assertNotIn("Unreachable", output)

    def test_self_tests_bypass_broken_project_runner(self):
        """Broken project runner - Self-tests still run"""
        self.write(COMPONENTS / "home/test_trap.py", IMPORT_TRAP)
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)
        self.write(
            "tools/test-runner/execution/project.py",
            IMPORT_TRAP,
        )

        run = self.run_tests("--self-test")

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertRegex(run.stderr, r"Total: +1\n")
        self.assertIn("Runner self-tests", run.stderr)
        self.assertFalse(any(self.home.iterdir()))
        self.assertIn("tools/test-runner - Project", run.stderr)
        self.assertFalse(self.report.exists())

    def test_self_test_rejects_directory_arguments(self):
        """Self-test with directories - Rejects the command"""
        run = self.run_tests("--self-test", "tests")

        self.assertEqual(2, run.returncode)
        self.assertIn("--self-test", run.stderr)
        self.assertFalse(self.report.exists())

    def test_self_tests_preserve_the_project_report(self):
        """Self-tests - Preserve the last project report"""
        previous = b"Last project report\n"
        self.report.parent.mkdir(parents=True)
        self.report.write_bytes(previous)

        failed = self.run_tests("--self-test")
        self.assertEqual(1, failed.returncode)
        self.assertEqual(previous, self.report.read_bytes())

        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)
        passed = self.run_tests("--self-test")
        self.assertEqual(0, passed.returncode)
        self.assertEqual(previous, self.report.read_bytes())

    def test_self_test_includes_nested_runner_tests(self):
        """Nested self-tests - Run with their parent suite"""
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)
        nested = SELF_TESTS / "open-tofu/test_nested.py"
        self.write(nested, FAILING_TEST)

        run = self.run_tests("--self-test")

        self.assertEqual(1, run.returncode)
        self.assertIn("Simulated gateway failure", run.stderr)
        self.assertRegex(run.stderr, r"Total: +2\n")

    def test_self_test_import_exit_cannot_hide_later_failures(self):
        """Import exits early - Still reports later failures"""
        self.write(
            SELF_TESTS / "test_self.py", "raise SystemExit(0)"
        )
        self.write(SELF_TESTS / "test_site.py", FAILING_TEST)

        run = self.run_tests("--self-test")

        self.assertEqual(1, run.returncode)
        self.assertIn("SystemExit", run.stderr)
        self.assertIn("Simulated gateway failure", run.stderr)
        self.assertFalse(self.report.exists())

    def test_invalid_selection_does_not_run_valid_sibling(self):
        """Invalid directory - Stops before running any test"""
        self.write(COMPONENTS / "home/test_trap.py", IMPORT_TRAP)

        run = self.run_tests(
            COMPONENTS / "home",
            COMPONENTS / "missing",
        )

        self.assertEqual(2, run.returncode)
        self.assertIn("tests/components/missing", run.stderr)
        self.assertNotIn("Simulated import failure", run.stderr)
        self.assertFalse(self.report.exists())

    def test_same_file_names_and_import_error_in_one_run(self):
        """Duplicate filenames - Keeps both results"""
        self.write(COMPONENTS / "first/test_ports.py", FAILING_TEST)
        self.write(COMPONENTS / "second/test_broken.py", IMPORT_TRAP)
        self.write(COMPONENTS / "third/test_ports.py", PASSING_TEST)
        self.write(
            COMPONENTS / "unselected/test_trap.py",
            IMPORT_TRAP,
        )

        run = self.run_tests(
            COMPONENTS / "second",
            COMPONENTS / "third",
            COMPONENTS / "first",
            COMPONENTS / "third",
        )

        self.assertEqual(1, run.returncode, run.stderr)
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stdout, report):
            self.assertEqual(2, output.count("test_ports.py  "))
            self.assertIn("Simulated gateway failure", output)
            self.assertIn("Simulated import failure", output)
            self.assertIn("test_project", output)
            self.assertNotIn("test_trap", output)

    def test_report_write_error_fails_the_run(self):
        """Report write error - Fails the run"""
        self.write(COMPONENTS / "home/test_network.py", PASSING_TEST)
        self.write(".cache/test-runner", "Occupied")

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("test_network.py  PASS", run.stdout)
        expected = str(Path(".cache/test-runner/overview.md"))
        self.assertIn(expected, run.stderr)

    def test_changed_directory_cannot_redirect_the_next_suite(self):
        """Directory change - Starts next suite at the root"""
        self.write(
            COMPONENTS / "home/test_first.py",
            'import os\nos.chdir("..")\n' + IMPORT_TRAP,
        )
        check_directory = """\
import unittest
from pathlib import Path

class DirectoryTests(unittest.TestCase):
    def test_runs_at_repository_root(self):
        repository = Path(__file__).resolve().parents[3]
        self.assertEqual(repository, Path.cwd())
"""
        self.write(
            COMPONENTS / "home/test_second.py",
            check_directory,
        )

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        location = COMPONENTS / "home/test_first.py"
        self.assertIn(f"{location}:3", run.stdout)
        self.assertIn("test_second.py  PASS", run.stdout)
        self.assertTrue(self.report.exists())
        self.assertFalse((self.outside / "tests").exists())

    def test_invalid_syntax_points_to_the_source_line(self):
        """Syntax error - Identifies the source line"""
        file = COMPONENTS / "home/test_invalid.py"
        self.write(file, "import unittest\nif :\n")
        self.write(COMPONENTS / "home/test_valid.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn(f"{file}:2", run.stdout)
        self.assertIn(f"{file}:2", self.report.read_text("utf-8"))
        self.assertIn("test_valid.py  PASS", run.stdout)

    def test_null_byte_points_to_the_broken_file(self):
        """Corrupt file - Identifies the source path"""
        source = COMPONENTS / "test_corrupt.py"
        self.write(source, "\x00")

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn(str(source), run.stdout)
        self.assertNotIn("project.py", run.stdout)

    def test_late_skip_keeps_earlier_failure(self):
        """Late skip - Preserves earlier failures"""
        skip_later = """
class RemoteTests(unittest.TestSuite):
    def run(self, result, debug=False):
        raise unittest.SkipTest("VPN disabled")

def load_tests(loader, tests, pattern):
    tests.addTest(RemoteTests())
    return tests
"""
        self.write(
            COMPONENTS / "a/test_site.py",
            FAILING_TEST + skip_later,
        )
        self.write(COMPONENTS / "b/test_vlan.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stdout, report):
            self.assertIn("Simulated gateway failure", output)
            self.assertIn("VPN disabled", output)
            self.assertIn("test_project", output)

    def test_skipped_module_with_no_test_cases_cannot_pass(self):
        """Skipped module - Reports no tests ran"""
        self.write(
            COMPONENTS / "test_home.py",
            'import unittest\nraise unittest.SkipTest("No router")',
        )

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("NO TESTS", run.stdout)
        self.assertIn("No router", run.stdout)

    def test_skipped_loader_does_not_count_as_a_project_case(self):
        """Skipped loader - Counts no project cases"""
        skipped = """\
import unittest

def load_tests(loader, tests, pattern):
    raise unittest.SkipTest("Router unavailable")
"""
        self.write(COMPONENTS / "test_home.py", skipped)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("NO TESTS", run.stdout)
        self.assertIn("Router unavailable", run.stdout)

    def test_failed_import_leaves_no_partial_module(self):
        """Broken import - Discards the incomplete module"""
        self.write(
            COMPONENTS / "a/test_router.py",
            'import unittest\nport = 22\n'
            'raise unittest.SkipTest("No router")',
        )
        self.write(
            COMPONENTS / "b/test_vpn.py",
            "from tests.components.a.test_router import port\n"
            + PASSING_TEST,
        )

        run = self.run_tests()

        self.assertIn("test_vpn.py  SKIP", run.stdout)
        self.assertNotIn("test_project", run.stdout)

    def test_imported_cases_run_only_under_their_own_module(self):
        """Imported cases - Run once in the defining file"""
        alias = "\nRouter = ProjectTests\n"
        self.write(
            COMPONENTS / "a/test_router.py",
            PASSING_TEST + alias,
        )
        self.write(
            COMPONENTS / "b/test_vpn.py",
            "from tests.components.a.test_router "
            "import ProjectTests\n"
            "class VpnTests(ProjectTests):\n"
            "    pass\n"
            "def load_tests(loader, tests, pattern):\n"
            "    return tests\n",
        )

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual(1, run.stdout.count("ProjectTests.test_"))
        self.assertEqual(1, run.stdout.count("VpnTests.test_"))

    def test_dotted_path_cannot_import_a_runner_test(self):
        """Dotted directory - Cannot import runner tests"""
        self.write(
            COMPONENTS / "tools/test-runner.sub/test_case.py",
            PASSING_TEST,
        )
        self.write(SELF_TESTS / "sub/test_case.py", IMPORT_TRAP)

        run = self.run_tests()

        self.assertNotIn("Simulated import failure", run.stdout)
        self.assertIn("test-runner.sub", run.stdout)

    def test_dotted_scenario_alias_keeps_valid_siblings(self):
        """Dotted directory - Fails before package lookup"""
        self.write(LAB_SCENARIOS / "test_case.py", IMPORT_TRAP)
        self.write(
            "tests/scenarios.tools.lab/test_case.py",
            IMPORT_TRAP,
        )
        self.write(
            COMPONENTS / "scenarios.tools.lab/test_case.py",
            PASSING_TEST,
        )
        self.write(COMPONENTS / "lab/test_ready.py", PASSING_TEST)

        run = self.run_tests()
        self.assertEqual(1, run.returncode)
        self.assertIn("remove dots", run.stdout)
        self.assertIn("test_ready.py  PASS", run.stdout)
        self.assertNotIn("Simulated import failure", run.stdout)

    def test_current_source_wins_over_stale_bytecode(self):
        """Stale bytecode - Uses the current source"""
        file = COMPONENTS / "test_cached.py"
        self.write(file, PASSING_TEST)
        source = self.project / file
        previous = source.stat()
        timestamp = py_compile.PycInvalidationMode.TIMESTAMP
        py_compile.compile(
            str(source),
            doraise=True,
            invalidation_mode=timestamp,
        )

        self.write(file, PASSING_TEST.replace("pass", "if :"))
        os.utime(source, (previous.st_atime, previous.st_mtime))
        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("SyntaxError", run.stdout)

    def test_unevaluated_methods_cannot_pass(self):
        """Unevaluated methods - Rejects invalid tests"""
        coroutine = PASSING_TEST.replace("def test", "async def test")
        generator = PASSING_TEST.replace("pass", "yield 1")
        self.write(COMPONENTS / "test_async.py", coroutine)
        self.write(COMPONENTS / "test_generator.py", generator)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("IsolatedAsyncioTestCase", run.stdout)
        self.assertIn("cannot be generators", run.stdout)

    def test_unsupported_coroutines_cannot_pass_either_mode(self):
        """Unsupported coroutines - Fail in both modes"""
        for method in ("runTest", "setUp"):
            source = PASSING_TEST.replace(
                "def test_project", f"async def {method}"
            )
            if method == "setUp":
                source += "\n    def test_port(self): pass\n"
            self.write(COMPONENTS / "test_project.py", source)
            self.write(SELF_TESTS / "test_self.py", source)

            for arguments in ([], ["--self-test"]):
                with self.subTest(method=method, args=arguments):
                    run = self.run_tests(*arguments)
                    self.assertEqual(1, run.returncode)
                    self.assertIn(method, run.stdout + run.stderr)

    def test_async_case_actually_awaits_the_test(self):
        """Async test - Awaits the assertion"""
        test = FAILING_TEST.replace("def test", "async def test")
        test = test.replace("TestCase", "IsolatedAsyncioTestCase")
        self.write(COMPONENTS / "test_async.py", test)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("Simulated gateway failure", run.stdout)

    def test_unreadable_directory_does_not_hide_siblings(self):
        """Unreadable directory - Runs accessible suites"""
        self.write(COMPONENTS / "denied/test_trap.py", IMPORT_TRAP)
        self.write(COMPONENTS / "home/test_ready.py", PASSING_TEST)
        denied = self.project / COMPONENTS / "denied"
        self.addCleanup(denied.chmod, 0o700)
        denied.chmod(0)
        if os.access(denied, os.R_OK):
            self.skipTest("Process can read restricted directories")

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stdout, report):
            self.assertIn("denied/", output)
            self.assertIn("ERROR", output)
            self.assertIn("test_project", output)
            self.assertNotIn("Simulated import failure", output)

    def test_unprintable_exception_cannot_abort_reporting(self):
        """Unprintable error - Keeps later results"""
        broken = """
class Broken(Exception):
    def __str__(self):
        raise RuntimeError("Simulated formatting error")

raise Broken()
"""
        self.write(COMPONENTS / "test_broken.py", broken)
        skip = "import unittest\nraise unittest.SkipTest(Broken())"
        broken_skip = broken.replace("raise Broken()", skip)
        self.write(COMPONENTS / "test_skip.py", broken_skip)
        message = r'raise ValueError("\udcff")'
        self.write(COMPONENTS / "test_message.py", message)
        self.write(COMPONENTS / "test_ready.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stdout, report):
            self.assertIn("Broken", output)
            self.assertIn(r"\udcff", output)
            self.assertIn("test_project", output)

    def test_input_manifest_changes_while_acquiring_locks(self):
        """Stale plan - Reject changed declarations before import"""
        test = LAB_SCENARIOS / "test_lab.py"
        dependency = Path("tools/sample.txt")
        self.write_file(dependency, "original")
        self.write_scenario(
            test,
            IMPORT_MARKER + GUARDED_TEST + """
        Path("tools/sample.txt").write_text("changed")
        self.before_boot()
        self.disposed()
""",
            "GuardedTests.test_start",
        )
        bad = LAB_SCENARIOS / "test_bad.name.py"
        self.write_file(bad, IMPORT_TRAP)
        locks = self.runner / "execution/locks.py"
        with locks.open("a", encoding="utf-8") as source:
            source.write("""
import json

original_hold = hold

@contextmanager
def hold(targets, run_id):
    with original_hold(targets, run_id) as lease:
        manifest = targets[0].path.with_name("manifest.json")
        data = json.loads(manifest.read_text())
        data["files"]["test_lab.py"]["inputs"] = ["tools/sample.txt"]
        manifest.write_text(json.dumps(data))
        yield lease
""")

        run = self.run_tests("--scenarios")

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse((self.project / "started").exists())
        actual = (self.project / dependency).read_text()
        self.assertEqual("original", actual)
        for output in (run.stderr, self.report.read_text()):
            self.assertIn(str(bad), output)
            self.assertIn("dots before the .py suffix", output)
            self.assertIn("manifest.json", output)

    def test_rediscovery_reports_new_errors_and_lost_tests(self):
        """Shadowed package - Fail even if its test bytes survive"""
        test = COMPONENTS / "tools/demo/test_ready.py"
        source = """\
import unittest
from pathlib import Path

class Demo(unittest.TestCase):
    def test_shadow(self):
        parent = Path(__file__).parent.parent
        (parent / "demo.py").touch()
        (parent / "test_new.invalid.py").touch()
"""
        self.write(test, source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        for output in (run.stderr, self.report.read_text()):
            self.assertIn(f"MISSING {test}", output)
            self.assertIn("test_new.invalid.py", output)
            self.assertIn("unexpected import", output)

    def test_input_report_names_affected_cases_and_shared_files(self):
        """Changed inputs - Keep results and name affected cases"""
        # Only the first file fits until the input change stops us.
        self.simulate_capacity((512, 10, 1))
        test = LAB_SCENARIOS / "test_inputs.py"
        self.write_file("tools/sample.txt", "original")
        self.write_file(test, """\
import unittest
from pathlib import Path

class Lab(unittest.TestCase):
    def test_a(self):
        Path("tools/sample.txt").write_text("changed")
        Path(__file__).with_name("helper.py").touch()

    def test_b(self):
        raise AssertionError("Should not run")
""")
        self.declare(test, {
            "memory_mib": 1,
            "cases": {
                "Lab.test_a": {"inputs": ["tools/sample.txt"]},
                "Lab.test_b": {},
            },
        })
        self.write_scenario(
            LAB_SCENARIOS / "test_later.py",
            GUARDED_TEST,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios")

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertRegex(run.stderr, r"Total: +1\n")
        report = self.report.read_text()
        for output in (run.stderr, run.stdout, report):
            self.assertIn("CHANGED tools/sample.txt", output)
            self.assertIn(f"{test}::Lab.test_a", output)
            self.assertNotIn(f"{test}::Lab.test_b", output)
            self.assertIn("All selected tests", output)
        self.assertIn("Lab.test_a  PASS", run.stdout)
        self.assertIn("Lab.test_b  BLOCKED", run.stdout)
        self.assertIn("GuardedTests.test_start  BLOCKED", run.stdout)
        self.assertFalse((self.project / "started").exists())

    def test_input_inventory_precedes_imports(self):
        """Input evidence - Capture original bytes before loading"""
        test = COMPONENTS / "home/test_router.py"
        source = """\
from pathlib import Path

runs = Path(".cache/test-runner/runs")
lock, = runs.glob("*/inputs.lock")
Path("saved").write_bytes(lock.read_bytes())
""" + PASSING_TEST
        self.write(test, source)

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        saved = self.project / "saved"
        files = json.loads(saved.read_bytes())
        expected = sha256(source.encode()).hexdigest()
        self.assertEqual(expected, files[str(test)])
        self.assertIn(str(test.with_name("manifest.json")), files)
        self.assertIn("tools/test-runner/execution/project.py", files)

    def test_input_edit_during_import_blocks_the_next_import(self):
        """Import drift - Never import a changed sibling"""
        later = COMPONENTS / "home/test_z.py"
        edit = (
            "from pathlib import Path\n"
            f"with Path({str(later)!r}).open('a') as source:\n"
            "    source.write('# edited')\n"
        )
        self.write(COMPONENTS / "home/test_a.py", edit + PASSING_TEST)
        self.write(later, IMPORT_MARKER + PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertIn(f"CHANGED {later}", run.stderr)
        self.assertIn("CHANGED", self.report.read_text())

    def test_input_edit_blocks_an_already_loaded_component(self):
        """Dispatch drift - Never execute an outdated suite"""
        first = COMPONENTS / "home/test_a.py"
        second = COMPONENTS / "home/test_z.py"
        edit = "Path('tests/components/home/helper.py').touch()"
        imports = "from pathlib import Path\n"
        earlier = PASSING_TEST.replace("pass", edit)
        self.write(first, imports + earlier)
        marker = "Path('ran').touch()"
        later = PASSING_TEST.replace("pass", marker)
        self.write(second, imports + later)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "ran").exists())
        expected = "ADDED tests/components/home/helper.py"
        self.assertIn(expected, run.stderr)
        self.assertIn("BLOCKED", self.report.read_text())

    def test_input_edit_releases_blocked_component_fixture(self):
        """Blocked component - Release its fixture without setup"""
        test = COMPONENTS / "home/test_ready.py"
        source = """\
import unittest
from pathlib import Path

fixture = Path("fixture")
fixture.touch(exist_ok=False)
unittest.addModuleCleanup(Path("cleaned").touch)
unittest.addModuleCleanup(fixture.unlink)
Path(__file__).write_text("# edited")

def setUpModule():
    Path("setup").touch()

class Ready(unittest.TestCase):
    def test_ready(self):
        Path("ran").touch()
"""
        self.write(test, source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn(f"CHANGED {test}", run.stderr)
        self.assertIn("test_ready.py  BLOCKED", run.stdout)
        self.assertFalse((self.project / "setup").exists())
        self.assertFalse((self.project / "ran").exists())
        self.assertFalse((self.project / "fixture").exists())
        self.assertTrue((self.project / "cleaned").exists())

    def test_input_edit_blocks_the_next_scenario_case(self):
        """Case dispatch - Stop before running a stale scenario"""
        path = LAB_SCENARIOS / "test_lab.py"
        source = """\
from pathlib import Path
import unittest

def tearDownModule():
    Path("cleaned").touch()

class Lab(unittest.TestCase):
    def test_a(self):
        Path(__file__).with_name("manifest.json").unlink()

    def test_b(self):
        Path("ran").touch()
"""
        self.write_file(path, source)
        self.declare(path, {
            "memory_mib": 1,
            "cases": {"Lab.test_a": {}, "Lab.test_b": {}},
        })

        run = self.run_tests("--scenarios")

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "ran").exists())
        self.assertTrue((self.project / "cleaned").exists())
        self.assertIn("MISSING", run.stderr)
        self.assertIn("manifest.json", self.report.read_text())

    def test_input_edit_in_last_test_invalidates_the_report(self):
        """Final check - Keep earlier failures alongside drift"""
        self.write(COMPONENTS / "home/test_a.py", FAILING_TEST)
        test = COMPONENTS / "home/test_z.py"
        edit = "Path(__file__).write_bytes(b'changed')"
        source = PASSING_TEST.replace("pass", edit)
        self.write(test, "from pathlib import Path\n" + source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        for text in (run.stderr, self.report.read_text()):
            self.assertIn("Simulated gateway failure", text)
            self.assertIn(f"CHANGED {test}", text)
            self.assertIn("ERROR", text)

    def test_input_edit_in_passing_test_fails_the_run(self):
        """Changed inputs - A passing assertion cannot hide drift"""
        test = COMPONENTS / "home/test_router.py"
        edit = "Path(__file__).write_bytes(b'changed')"
        source = PASSING_TEST.replace("pass", edit)
        self.write(test, "from pathlib import Path\n" + source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("CHANGED", run.stderr)
        self.assertIn("ERROR", self.report.read_text())
        self.assertIn("ProjectTests.test_project  PASS", run.stdout)
        report = self.report.read_text()
        for output in (run.stderr, run.stdout, report):
            self.assertIn(f"Affected: {test}", output)

    def test_input_new_test_in_a_new_selected_folder_stops_run(self):
        """New tests - Report the new path without importing it"""
        source = """\
from pathlib import Path
import unittest

class Change(unittest.TestCase):
    def test_add(self):
        folder = Path("tests/components/new")
        folder.mkdir()
        (folder / "test_new.py").write_text("raise RuntimeError")
"""
        self.write(COMPONENTS / "home/test_edit.py", source)

        narrow = self.run_tests("tests/components/home")
        self.assertEqual(0, narrow.returncode, narrow.stderr)
        added = COMPONENTS / "new/test_new.py"
        (self.project / added).unlink()
        (self.project / added.parent).rmdir()

        full = self.run_tests()
        self.assertEqual(1, full.returncode, full.stderr)
        self.assertIn(f"ADDED {added}", full.stderr)
        self.assertIn("ADDED", self.report.read_text())

    def test_input_edit_stops_boot_before_reservation(self):
        """Launch guard - Recheck even inside a running case"""
        dependency = Path("tools/sample.txt")
        self.write_file(dependency, "first")
        test = LAB_SCENARIOS / "test_lab.py"
        self.write_file(test, GUARDED_TEST + """
        Path("tools/sample.txt").write_text("other")
        self.before_boot()
        Path("granted").touch()
        self.disposed()
""")
        self.declare(test, {
            "inputs": [str(dependency)],
            "memory_mib": 1,
            "cases": {"GuardedTests.test_start": {}},
        })

        run = self.run_tests("--scenarios", LAB_SCENARIOS)

        self.assertFalse((self.project / "granted").exists())
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn(f"CHANGED {dependency}", run.stderr)
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_history_keeps_failures_and_compares_the_next_run(self):
        """Published history - Compare identical selections"""
        test = COMPONENTS / "home/test_failure.py"
        self.write(test, FAILING_TEST)

        failed = self.run_tests()
        self.assertEqual(1, failed.returncode, failed.stderr)
        history = self.project / ".local/test-results"
        self.assertTrue(history.is_dir())
        first, = history.iterdir()
        data = json.loads((first / "results.json").read_bytes())
        self.assertEqual("FAIL", data["outcome"])
        self.assertEqual(str(test), data["planned"][0]["path"])
        saved = (first / "overview.md").read_bytes()
        self.assertEqual(self.report.read_bytes(), saved)
        self.assertIn(b"Simulated gateway failure", saved)

        self.write(test, PASSING_TEST)
        retry = self.run_tests()
        self.assertEqual(0, retry.returncode, retry.stderr)
        self.assertIn(first.name, retry.stderr)
        self.assertIn(f"CHANGED {test}", retry.stderr)
        self.assertEqual(saved, (first / "overview.md").read_bytes())
        second, = set(history.iterdir()) - {first}
        data = json.loads((second / "results.json").read_bytes())
        self.assertEqual("PASS", data["outcome"])
        self.assertEqual(first.name, data["previous_id"])
        self.assertEqual([f"CHANGED {test}"], data["notices"])
        self.assertEqual([], data["input_changes"])

    def test_history_excludes_non_project_modes(self):
        """Runner modes - Leave project evidence alone"""
        self.write(COMPONENTS / "home/test_ok.py", PASSING_TEST)
        self.write(SELF_TESTS / "test_self.py", PASSING_TEST)
        self.write_scenario(
            LAB_SCENARIOS / "test_lab.py",
            GUARDED_TEST,
            "GuardedTests.test_start",
        )

        for flag in ("--verify", "--mock-test", "--self-test"):
            with self.subTest(flag=flag):
                result = self.run_tests(flag)
                self.assertEqual(0, result.returncode, result.stderr)
                history = self.project / ".local/test-results"
                self.assertFalse(history.exists())
                runs = self.report.parent / "runs"
                self.assertFalse(runs.exists())

    def test_history_keeps_interrupted_runs_out_of_results(self):
        """Interrupted imports - Keep only the staged evidence"""
        source = 'raise KeyboardInterrupt("Stop here")'
        self.write(COMPONENTS / "home/test_stop.py", source)

        run = self.run_tests()

        self.assertNotEqual(0, run.returncode)
        self.assertIn("Stop here", run.stderr)
        history = self.project / ".local/test-results"
        self.assertFalse(history.exists())
        runs = self.report.parent / "runs"
        self.assertEqual(1, len(list(runs.glob("*/inputs.lock"))))

    def test_history_drift_matches_the_cached_overview(self):
        """Drift - Publish the incomplete decision in both reports"""
        path = COMPONENTS / "home/test_edit.py"
        edit = "Path(__file__).write_bytes(b'changed')"
        source = PASSING_TEST.replace("pass", edit)
        self.write(path, "from pathlib import Path\n" + source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        history = self.project / ".local/test-results"
        directory, = history.iterdir()
        data = json.loads((directory / "results.json").read_bytes())
        self.assertEqual("INCOMPLETE", data["outcome"])
        expected = [
            f"CHANGED {path}",
            f"  Affected: {path}",
        ]
        self.assertEqual(expected, data["input_changes"])
        archived = (directory / "overview.md").read_bytes()
        self.assertIn(b"INCOMPLETE", archived)
        self.assertEqual(archived, self.report.read_bytes())

    def test_history_tampering_never_publishes_a_success(self):
        """Lost evidence - Preserve terminal and cache reporting"""
        source = """\
from pathlib import Path

runs = Path(".cache/test-runner/runs")
lock, = runs.glob("*/inputs.lock")
lock.write_bytes(b"{}")
""" + PASSING_TEST
        self.write(COMPONENTS / "home/test_router.py", source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("Cannot save history", run.stderr)
        self.assertIn("inputs.lock", run.stderr)
        self.assertTrue(self.report.exists())
        cached = self.report.read_text()
        self.assertIn("ERROR", cached)
        self.assertIn("Cannot save history", cached)
        self.assertIn("inputs.lock", cached)
        self.assertRegex(cached, r"ProjectTests\.test_project +PASS")
        history = self.project / ".local/test-results"
        self.assertFalse(history.exists())

    def test_history_records_ordinary_skips_as_test_results(self):
        """Component skip - Keep the reason and the ordinary exit"""
        source = PASSING_TEST.replace("pass", "self.skipTest('away')")
        self.write(COMPONENTS / "home/test_skip.py", source)

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        history = self.project / ".local/test-results"
        directory, = history.iterdir()
        data = json.loads((directory / "results.json").read_bytes())
        self.assertEqual([], data["user_skips"])
        archived = (directory / "overview.md").read_bytes()
        self.assertIn(b"SKIP", archived)
        self.assertIn(b"away", archived)
        self.assertEqual(archived, self.report.read_bytes())

    def test_history_empty_run_cannot_write_through_cache_link(self):
        """Empty selection - Preserve the archived overview"""
        self.write(COMPONENTS / "home/test_ok.py", PASSING_TEST)
        first = self.run_tests()
        self.assertEqual(0, first.returncode, first.stderr)
        history = self.project / ".local/test-results"
        archive, = history.iterdir()
        report = archive / "overview.md"
        original = report.read_bytes()

        self.report.parent.rename(self.project / "old-cache")
        self.report.parent.symlink_to(archive)
        empty = COMPONENTS / "empty"
        (self.project / empty).mkdir()
        run = self.run_tests(empty)

        self.assertEqual(original, report.read_bytes())
        self.assertEqual(1, run.returncode)
        self.assertIn("Cannot write", run.stderr)

    def test_history_rejects_cache_redirect_during_execution(self):
        """Lost staging folder - Never write into a previous run"""
        test = COMPONENTS / "home/test_ok.py"
        self.write(test, PASSING_TEST)
        first = self.run_tests()
        self.assertEqual(0, first.returncode, first.stderr)
        history = self.project / ".local/test-results"
        archive, = history.iterdir()
        report = archive / "overview.md"
        original = report.read_bytes()

        redirect = """\
from pathlib import Path
archive, = Path(".local/test-results").iterdir()
cache = Path(".cache/test-runner")
cache.rename("old-cache")
cache.symlink_to(archive.resolve())
"""
        self.write(test, redirect + FAILING_TEST)
        run = self.run_tests()

        self.assertEqual(original, report.read_bytes())
        self.assertEqual(1, run.returncode)
        self.assertIn("Cannot save history", run.stderr)
        self.assertIn("Cannot write", run.stderr)

    def test_history_cached_diagnostics_are_private(self):
        """Cache permissions - Protect the copy in a shared folder"""
        self.report.parent.mkdir(parents=True)
        self.report.parent.chmod(0o755)
        source = "import os\nos.umask(0o022)\n" + FAILING_TEST
        self.write(COMPONENTS / "home/test_error.py", source)

        run = self.run_tests()

        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("Simulated gateway", self.report.read_text())
        self.assertEqual(0o600, self.report.stat().st_mode & 0o777)
        mode = self.report.parent.stat().st_mode
        self.assertEqual(0o755, mode & 0o777)

    def test_guest_disk_grant_uses_measured_mount_and_run_id(self):
        ssd = self.outside / "ssd"
        ssd.mkdir()
        images = ssd / "images"
        images.mkdir()
        original = images / "base"
        original.write_bytes(b"untouched")
        mount_id = visible_mount_id(ssd)
        entry = f"{mount_id} 1 8:1 /bind {ssd} rw - x y rw\n"
        self.write("mountinfo", entry)
        probe = self.runner / "execution/linux_capacity.py"
        with probe.open("a", encoding="utf-8") as stream:
            stream.write("""
from execution import guest_storage
guest_storage.MOUNTS = Path("mountinfo")

def probe(scratch, results, *, guest_root):
    assert guest_root == Path.cwd().parent / "ssd"
    guest_storage.check_mount(guest_root)
    with Path("probes").open("a") as log:
        print(guest_root, file=log)
    return Capacity(512, 28, 1, guest_disk_mib=28,
                    guest_shares_scratch=True)
""")
        path = LAB_SCENARIOS / "test_guest.py"
        self.declare(path, {
            "memory_mib": 512,
            "storage_mib": 8,
            "guest_disk_mib": 20,
            "cases": {"Disk.test_start": {}},
        })
        self.write(path, """\
from pathlib import Path
from execution.steps import Scenario

class Disk(Scenario):
    def test_start(self):
        self.assertFalse(Path("..", "ssd", "runs").exists())
        directory = self.before_boot()
        (directory / "disk").touch()
        Path("granted").write_text(str(directory))
        self.disposed()
""")
        with patch.dict(os.environ, MAGNUM_OPUS_LAB_SSD=str(ssd)):
            run = self.run_tests(
                "--scenarios", timeout=TIMEOUT_SECONDS
            )
        self.assertEqual(0, run.returncode, run.stderr + run.stdout)
        data = self.capacity_history()
        planned, = data["planned"]
        self.assertEqual(8, planned["storage_mib"])
        self.assertEqual(20, planned["guest_disk_mib"])
        expected = ssd / "runs" / data["run_id"]
        granted = (self.project / "granted").read_text()
        self.assertEqual(str(expected), granted)
        self.assertFalse(expected.exists())
        self.assertEqual(b"untouched", original.read_bytes())
        probes = (self.project / "probes").read_text().splitlines()
        # Preflight, dispatch and launch each need a fresh probe.
        self.assertGreaterEqual(len(probes), 3)

    def test_capacity_stops_before_import_without_confirmation(self):
        """Non-interactive shortage - Preserve the full selection"""
        self.simulate_capacity((511, 20, 1))
        path = LAB_SCENARIOS / "test_large.py"
        self.write_scenario(
            path, IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertIn("INCOMPLETE", run.stdout)
        self.assertIn("non-interactive", run.stderr)
        expected = "required 512 MiB, available 511 MiB"
        self.assertIn(expected, run.stderr)
        data = self.capacity_history()
        self.assertEqual("INCOMPLETE", data["outcome"])
        self.assertEqual([], data["user_skips"])
        self.assertEqual(str(path), data["planned"][0]["path"])

    def capacity_history(self):
        history = self.project / ".local/test-results"
        directory, = history.iterdir()
        report = directory / "overview.md"
        saved = report.read_bytes()
        self.assertEqual(self.report.read_bytes(), saved)
        return json.loads((directory / "results.json").read_bytes())

    def test_capacity_keeps_loader_order_and_cleanup(self):
        """Partial selection - Keep loader order and module cleanup"""
        self.simulate_capacity((128, 40, 1), answer="skip\n")
        path = LAB_SCENARIOS / "test_partial.py"
        self.write_file(path, """\
from pathlib import Path
import unittest

def note(event):
    with Path("events").open("a") as stream:
        print(event, file=stream)

unittest.addModuleCleanup(note, "cleanup")

def setUpModule():
    note("setup")

def tearDownModule():
    note("teardown")

class Lab(unittest.TestCase):
    def test_a(self):
        note(self.marker)

    def test_b(self):
        note("must not run")

    def test_c(self):
        note("first")

def load_tests(loader, tests, pattern):
    last = Lab("test_a")
    last.marker = "last"
    order = [Lab("test_c"), Lab("test_b"), last]
    return unittest.TestSuite([unittest.TestSuite(order)])
""")
        self.declare(path, {
            "memory_mib": 128,
            "cases": {
                "Lab.test_a": {},
                "Lab.test_b": {"memory_mib": 129, "storage_mib": 41},
                "Lab.test_c": {},
            },
        })
        other = LAB_SCENARIOS / "test_unfit.py"
        self.write_scenario(
            other, IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertEqual(
            ["setup", "first", "last", "teardown", "cleanup"],
            (self.project / "events").read_text().splitlines(),
        )
        self.assertIn("2/2", run.stderr)
        self.assertRegex(run.stderr, r"Skipped by user: +2")
        self.assertRegex(run.stderr, r"Total: +2")
        data = self.capacity_history()
        self.assertEqual("INCOMPLETE", data["outcome"])
        self.assertEqual(4, len(data["planned"]))
        self.assertEqual([], data["input_changes"])
        first, second = data["user_skips"]
        self.assertIn(f"{path} Lab.test_b", first)
        self.assertIn(f"{other} GuardedTests.test_start", second)
        for text in (
            run.stdout,
            self.report.read_text(),
            "\n".join(data["user_skips"]),
        ):
            text = " ".join(text.split())
            self.assertEqual(2, text.count("SKIPPED BY USER"))
            self.assertIn("Lab.test_b", text)
            self.assertIn("GuardedTests.test_start", text)
            self.assertIn("required 129 MiB, available 128 MiB", text)
            self.assertIn("required 41 MiB, available 40 MiB", text)
            self.assertIn("required 512 MiB, available 128 MiB", text)

    def test_capacity_rejects_loader_omission_even_when_skipped(self):
        """Broken loader - Validate all cases and release imports"""
        self.simulate_capacity((128, 40, 1), answer="skip\n")
        path = LAB_SCENARIOS / "test_loader.py"
        self.write_file(path, """\
from pathlib import Path
import unittest

unittest.addModuleCleanup(Path("cleaned").touch)

class Lab(unittest.TestCase):
    def test_a(self):
        Path("ran").touch()

    def test_b(self):
        pass

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([Lab("test_a")])
""")
        self.declare(path, {
            "memory_mib": 128,
            "cases": {
                "Lab.test_a": {},
                "Lab.test_b": {"memory_mib": 129},
            },
        })

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("declared scenario missing", run.stderr)
        self.assertTrue((self.project / "cleaned").exists())
        self.assertFalse((self.project / "ran").exists())
        self.assertIn("ERROR", self.report.read_text())
        data = self.capacity_history()
        self.assertEqual("INCOMPLETE", data["outcome"])

    def test_capacity_all_skipped_keeps_history(self):
        """All skipped - Never turn the run into an empty selection"""
        self.simulate_capacity((100, 8, 1), answer="skip\n")
        path = LAB_SCENARIOS / "test_large.py"
        self.write_scenario(
            path, IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        for text in (run.stdout, self.report.read_text()):
            self.assertIn("INCOMPLETE", text)
            self.assertIn("SKIPPED BY USER", text)
            self.assertNotIn("NO TESTS", text)
        data = self.capacity_history()
        self.assertEqual("INCOMPLETE", data["outcome"])
        skip, = data["user_skips"]
        self.assertIn("required 512 MiB, available 100 MiB", skip)
        self.assertRegex(run.stderr, r"Skipped by user: +1")
        self.assertRegex(run.stderr, r"Total: +0")

    def test_capacity_recheck_runs_only_after_recovery(self):
        """Recheck - No stale skips after increasing free space"""
        self.simulate_capacity(
            (512, 3, 1), (512, 4, 1), answer="recheck\n"
        )
        path = LAB_SCENARIOS / "test_disk.py"
        self.write_file(path, GUARDED_TEST)
        self.declare(path, {
            "memory_mib": 512,
            "storage_mib": 4,
            "cases": {"GuardedTests.test_start": {}},
        })

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("required 4 MiB, available 3 MiB", run.stderr)
        self.assertTrue((self.project / "started").exists())
        data = self.capacity_history()
        self.assertEqual("PASS", data["outcome"])
        self.assertEqual([], data["user_skips"])

    def test_capacity_result_disk_shortage_blocks_skipping(self):
        """Report space - A case skip cannot unblock publication"""
        self.simulate_capacity((100, 5, 0), answer="skip\nstop\n")
        path = LAB_SCENARIOS / "test_large.py"
        self.write_scenario(
            path, IMPORT_MARKER + GUARDED_TEST,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "imported").exists())
        self.assertIn("RESULTS DISK SPACE", run.stderr)
        self.assertIn("required 1 MiB, available 0 MiB", run.stderr)
        data = self.capacity_history()
        self.assertEqual("INCOMPLETE", data["outcome"])
        self.assertEqual([], data["user_skips"])

    def test_capacity_still_checks_inputs_of_skipped_cases(self):
        """Full plan - A skipped case retains its input hashes"""
        self.simulate_capacity((128, 40, 1), answer="skip\n")
        path = LAB_SCENARIOS / "test_small.py"
        self.write_file(path, GUARDED_TEST + """
        Path("tools/data.txt").write_text("changed")
""")
        self.declare(path, {
            "memory_mib": 128,
            "cases": {"GuardedTests.test_start": {}},
        })
        other = LAB_SCENARIOS / "test_large.py"
        self.write_file(other, IMPORT_MARKER + GUARDED_TEST)
        self.write_file("tools/data.txt", "original")
        self.declare(other, {
            "inputs": ["tools/data.txt"],
            "memory_mib": 512,
            "cases": {"GuardedTests.test_start": {}},
        })

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertTrue((self.project / "started").exists())
        self.assertFalse((self.project / "imported").exists())
        data = self.capacity_history()
        self.assertEqual("INCOMPLETE", data["outcome"])
        expected = [
            "CHANGED tools/data.txt",
            f"  Affected: {other}::GuardedTests.test_start",
        ]
        self.assertEqual(expected, data["input_changes"])
        skipped, = data["user_skips"]
        self.assertIn(str(other), skipped)

    def test_worker_scratch_stays_with_staging_until_cleanup(self):
        """Keep logs and temporary files on the preflight disk"""
        source = GUARDED_TEST + """
        import os
        import tempfile

        folder = Path(tempfile.gettempdir())
        self.assertEqual(folder, Path(os.environ["TMPDIR"]))
        runs = Path(".cache/test-runner/runs").resolve()
        staging, = runs.iterdir()
        self.assertTrue(folder.is_relative_to(staging), folder)
        self.assertEqual(0o700, folder.stat().st_mode & 0o777)
        self.assertTrue(os.path.samefile(1, folder / "stdout"))
        self.assertTrue(os.path.samefile(2, folder / "stderr"))
        with tempfile.NamedTemporaryFile(delete=False) as file:
            self.assertEqual(folder, Path(file.name).parent)
        Path("staging").write_text(str(staging))
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_scratch.py", source,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(0, run.returncode, run.stderr)
        staging = Path((self.project / "staging").read_text())
        self.assertFalse(staging.exists())
        history = self.capacity_history()
        self.assertEqual(staging.name, history["run_id"])
        self.assertEqual("PASS", history["outcome"])

    def test_scenario_files_overlap_and_keep_ordered_results(self):
        source = """\
from pathlib import Path
import os
import time
from execution.steps import Scenario

class Synthetic(Scenario):
    def test_ready(self):
        self.require_scenarios()
        Path("{own}").write_text(str(os.getpid()))
        deadline = time.monotonic() + 5
        while not Path("{peer}").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
"""
        for own, peer in (("one", "two"), ("two", "one")):
            self.write_scenario(
                Path(f"tests/scenarios/site/test_{own}.py"),
                source.format(own=own, peer=peer),
                "Synthetic.test_ready",
            )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(0, run.returncode, run.stderr)
        first = (self.project / "one").read_text()
        second = (self.project / "two").read_text()
        self.assertNotEqual(first, second)
        self.assertRegex(run.stderr, r"Total: +2\n")
        history = self.project / ".local/test-results"
        saved, = history.glob("*/results.json")
        data = json.loads(saved.read_bytes())
        self.assertEqual("PASS", data["outcome"])
        report = self.report.read_text()
        self.assertLess(
            report.index("test_one.py"), report.index("test_two.py")
        )

    def test_change_during_scenario_import_blocks_first_case(self):
        path = LAB_SCENARIOS / "test_stale.py"
        source = GUARDED_TEST + """
Path(__file__).with_name("manifest.json").unlink()
"""
        self.write_scenario(path, source, "GuardedTests.test_start")

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "started").exists())
        self.assertIn("MISSING", run.stderr)
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_skip_preserves_selected_instances_and_full_history(self):
        self.simulate_capacity((512, 10, 1), answer="skip\n")
        path = LAB_SCENARIOS / "test_cases.py"
        self.write_file(path, """\
from pathlib import Path
from execution.steps import Scenario

class Synthetic(Scenario):
    def test_small(self):
        self.require_scenarios()
        Path("small").write_text(self.marker)

    def test_large(self):
        Path("large").touch()

def load_tests(loader, suite, pattern):
    for test in suite:
        test.marker = "original instance"
    return suite
""")
        self.declare(path, {
            "memory_mib": 512,
            "cases": {
                "Synthetic.test_small": {},
                "Synthetic.test_large": {"memory_mib": 513},
            },
        })

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertFalse((self.project / "large").exists())
        self.assertEqual(
            "original instance", (self.project / "small").read_text()
        )
        self.assertRegex(run.stderr, r"Total: +1\n")
        self.assertRegex(run.stderr, r"Passed: +1\n")
        self.assertIn("INCOMPLETE", run.stdout)
        history = self.project / ".local/test-results"
        saved, = history.glob("*/results.json")
        data = json.loads(saved.read_bytes())
        self.assertEqual("INCOMPLETE", data["outcome"])
        self.assertEqual(
            {"Synthetic.test_small", "Synthetic.test_large"},
            {item["case"] for item in data["planned"]},
        )
        skip, = data["user_skips"]
        self.assertIn("Synthetic.test_large", skip)
        self.assertIn("SKIPPED BY USER - NOT ENOUGH RAM", skip)
        self.assertIn("required 513 MiB, available 512 MiB", skip)
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_changed_input_prevents_queued_file_import(self):
        self.simulate_capacity((512, 10, 1))
        source = GUARDED_TEST + """
        Path(__file__).with_name("manifest.json").unlink()
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_first.py",
            source,
            "GuardedTests.test_start",
        )
        self.write_scenario(
            LAB_SCENARIOS / "test_later.py",
            IMPORT_MARKER + PASSING_TEST,
            "ProjectTests.test_project",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertTrue((self.project / "started").exists())
        self.assertFalse((self.project / "imported").exists())
        self.assertIn("MISSING", run.stderr)
        self.assertIn("test_later.py", self.report.read_text())
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_changed_inputs_drain_active_peer_and_refuse_launch(self):
        peer = """\
import time
from pathlib import Path
from execution.steps import Scenario

class Active(Scenario):
    def test_first(self):
        Path("active").touch()
        deadline = time.monotonic() + 5
        while not Path("denied").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        Path("finished").touch()

    def test_next(self):
        Path("stale").touch()
"""
        path = LAB_SCENARIOS / "test_peer.py"
        self.write_file(path, peer)
        self.declare(path, {
            "memory_mib": 512,
            "cases": {
                "Active.test_first": {},
                "Active.test_next": {},
            },
        })
        other = GUARDED_TEST + """
        import time
        deadline = time.monotonic() + 5
        while not Path("active").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        Path(__file__).with_name("manifest.json").unlink()
        try:
            self.before_boot()
            Path("granted").touch()
        finally:
            Path("denied").touch()
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_change.py",
            other,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("MISSING", run.stderr)
        self.assertTrue((self.project / "finished").exists())
        self.assertFalse((self.project / "granted").exists())
        self.assertFalse((self.project / "stale").exists())
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_input_change_stops_before_later_class_setup(self):
        path = LAB_SCENARIOS / "test_change.py"
        self.write_file(path, """\
import unittest
from pathlib import Path

class Early(unittest.TestCase):
    def test_one(self):
        Path(__file__).with_name("manifest.json").unlink()

    @classmethod
    def tearDownClass(cls):
        Path("finished").touch()

class Later(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Path("setup").touch()

    def test_two(self):
        Path("ran").touch()
""")
        self.declare(path, {
            "memory_mib": 1,
            "cases": {"Early.test_one": {}, "Later.test_two": {}},
        })

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("MISSING", run.stderr)
        self.assertTrue((self.project / "finished").exists())
        self.assertFalse((self.project / "setup").exists())
        self.assertFalse((self.project / "ran").exists())
        self.assertFalse(list(self.home.rglob("*.pending")))

    def reject_receipt(self, mutation, reason):
        source = GUARDED_TEST + """
        send = self._reporter.send

        def corrupt(kind, *data):
            if kind == "result":
                name, title, elapsed, steps, item = data
                children = item["children"]
                blocked = dict(
                    label="Verify disposal", status="BLOCKED",
                    messages=[], children=[],
                )
                MUTATION
            return send(kind, *data)

        self._reporter.send = corrupt
""".replace("MUTATION", mutation)
        self.write_scenario(
            LAB_SCENARIOS / "test_receipt.py",
            source,
            "GuardedTests.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn(reason, run.stderr)
        self.assertEqual("ERROR", self.capacity_history()["outcome"])
        self.assertIn("test_receipt.py  ERROR", run.stdout)
        self.assertTrue((self.project / "started").exists())
        for output in (run.stdout, self.report.read_text()):
            self.assertIn("No confirmed result", output)
            self.assertNotIn("Case did not start", output)
        marker, = self.home.rglob("*.pending")
        self.assertIn("GuardedTests.test_start", marker.read_text())

    def test_receipt_blocked_step(self):
        self.reject_receipt(
            'children.append(blocked)\n'
            '                steps.append(('
            '"Verify disposal", "BLOCKED", "", None))',
            "Blocked check",
        )

    def test_receipt_blocked_subtest(self):
        self.reject_receipt(
            'children[0]["children"].append(blocked)',
            "Blocked check",
        )

    def test_receipt_missing_step(self):
        self.reject_receipt("steps.clear()", "Missing scenario step")

    def test_receipt_wrong_label(self):
        self.reject_receipt(
            'item["label"] = "Other.test_other"',
            "Wrong result label",
        )

    def test_receipt_documented_failure(self):
        source = """
from execution.steps import Scenario

class Synthetic(Scenario):
    def test_start(self):
        '''Verify shutdown'''
        self.step("Verify disposal")
        self.fail("Synthetic failure")
"""
        self.write_scenario(
            LAB_SCENARIOS / "test_receipt.py",
            source,
            "Synthetic.test_start",
        )

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertEqual("FAIL", self.capacity_history()["outcome"])
        self.assertIn("tools/lab - Verify shutdown", run.stdout)
        self.assertIn("Verify disposal  BLOCKED", run.stdout)
        self.assertIn("Synthetic failure", run.stderr)
        self.assertFalse(list(self.home.rglob("*.pending")))

    def test_changed_input_in_teardown_prevents_class_setup(self):
        self.check_class_transition("tearDownClass")

    def test_failed_setup_prevents_next_setup_after_change(self):
        self.check_class_transition("setUpClass")

    def check_class_transition(self, hook):
        path = LAB_SCENARIOS / "test_transition.py"
        self.write_file("fixture.txt", "original")
        self.write_file(path, f"""\
import unittest
from pathlib import Path

fixture = Path("fixture.txt")
unittest.addModuleCleanup(Path("cleaned").touch)

class Early(unittest.TestCase):
    @classmethod
    def {hook}(cls):
        fixture.write_text("changed")
        if "{hook}" == "setUpClass":
            raise RuntimeError("Failed fixture")

    def test_start(self):
        Path("early").touch()

class Later(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Path("read").write_text(fixture.read_text())
        fixture.write_text("original")

    def test_end(self):
        Path("later").touch()
""")
        self.declare(path, {
            "memory_mib": 1,
            "inputs": ["fixture.txt"],
            "cases": {"Early.test_start": {}, "Later.test_end": {}},
        })

        run = self.run_tests("--scenarios", timeout=TIMEOUT_SECONDS)
        self.assertFalse((self.project / "read").exists())
        self.assertFalse((self.project / "later").exists())
        self.assertTrue((self.project / "cleaned").exists())
        self.assertEqual(1, run.returncode, run.stderr)
        self.assertIn("CHANGED fixture.txt", run.stderr)
        history = self.capacity_history()
        self.assertEqual("INCOMPLETE", history["outcome"])
        self.assertFalse(list(self.home.rglob("*.pending")))
        if hook == "setUpClass":
            self.assertIn("Failed fixture", run.stderr)
        else:
            self.assertTrue((self.project / "early").exists())
