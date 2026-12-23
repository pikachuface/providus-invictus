import os
import py_compile
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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
LAUNCHERS = ("bin/run-tests", "tests/run-tests.sh")


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.outside = Path(temporary.name)
        self.project = self.outside / "owner's project"
        self.other_cache = self.outside / "other project"
        repository = Path(__file__).resolve().parents[2]
        self.runner = self.project / "tools/test-runner"
        shutil.copytree(
            src=repository / "tools/test-runner",
            dst=self.runner,
        )

        self.report = self.project / ".cache/test-runner/overview.md"
        self.write("tests/test-runner/test_self.py", IMPORT_TRAP)

    def write(self, name, source):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def run_tests(self, *arguments):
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
            env=os.environ | {"COLUMNS": "80"},
            capture_output=True,
            encoding="utf-8",
        )

    def run_shell(self, *arguments, launcher="tests/run-tests.sh"):
        repository = Path(__file__).resolve().parents[2]
        destination = self.project / launcher
        destination.parent.mkdir(exist_ok=True)
        shutil.copy(repository / launcher, destination)

        environment = os.environ.copy()
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        environment["PYTHONPYCACHEPREFIX"] = str(self.other_cache)

        return subprocess.run(
            [destination, *arguments],
            cwd=self.outside,
            env=environment,
            capture_output=True,
            encoding="utf-8",
        )

    def test_shell_help_and_usage(self):
        """Shell help - Names the command without running tests"""
        self.write("tests/test_trap.py", IMPORT_TRAP)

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
        self.write("tests/home lab/test_ports.py", PASSING_TEST)
        self.write("tests/site/test_route.py", FAILING_TEST)
        self.write("tests/other/test_trap.py", IMPORT_TRAP)

        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                run = self.run_shell(
                    "tests/home lab",
                    "tests/site",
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
        self.write("tests/test_cache.py", probe + PASSING_TEST)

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
        self.write("tests/test-runner/test_self.py", PASSING_TEST)

        run = self.run_shell("--self-test")

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertRegex(run.stderr, r"Total: +1\n")
        self.assertFalse(self.other_cache.exists())
        self.assertFalse(any(self.project.rglob("*.pyc")))

    def test_default_skips_runner_and_fixtures(self):
        """Default run - Skips self-tests and fixtures"""
        self.write("tests/home/open-tofu/test_vlan.py", PASSING_TEST)
        self.write("tests/home/simulation/test_trap.py", IMPORT_TRAP)

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("test_vlan.py  PASS", run.stdout)
        self.assertNotIn("test-runner", run.stdout)
        self.assertNotIn("test_trap.py", run.stdout)

    def test_installed_tests_cannot_shadow_local_suites(self):
        """Conflicting package - Loads local tests in both modes"""
        package = self.outside / "tests"
        package.mkdir()
        (package / "__init__.py").write_text(IMPORT_TRAP, "utf-8")
        self.write("tests/home/helper.py", "port = 22\n")
        self.write(
            "tests/home/test_router.py",
            "from .helper import port\n" + PASSING_TEST,
        )
        self.write("tests/test-runner/test_self.py", PASSING_TEST)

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
        self.write("tests/home/test_router.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("Simulated import failure", run.stdout)
        self.assertNotIn("test_router.py  PASS", run.stdout)

    def test_local_suites_can_read_fixtures(self):
        """Package resources - Loads the local fixture"""
        # Python 3.9 needs a regular package for resource loading.
        if sys.version_info < (3, 10):
            self.write("tests/__init__.py", "")
        self.write("tests/expected/port.txt", "22")
        source = """\
from importlib.resources import files

port = files("tests").joinpath("expected").joinpath("port.txt")
if port.read_text(encoding="utf-8") != "22":
    raise ValueError("Wrong port")
"""
        self.write("tests/test_ports.py", source + PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("test_ports.py  PASS", run.stdout)

    def test_explicit_self_test_directory_is_skipped(self):
        """Self-test directory - Stays out of project runs"""
        self.write("tests/docs/test_notes.py", PASSING_TEST)

        run = self.run_tests("tests/test-runner", "tests/docs")

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("test_notes.py  PASS", run.stdout)
        self.assertNotIn("test_self.py", run.stdout)

    def test_no_project_tests_cannot_pass_on_self_tests(self):
        """Empty project - Cannot pass on self-tests"""
        self.write("tests/test-runner/test_self.py", PASSING_TEST)

        run = self.run_tests()

        self.assertNotEqual(0, run.returncode)
        self.assertIn("ZERO TESTS were found under:", run.stdout)
        self.assertIn("--self-test", run.stdout)
        self.assertNotIn("test_self.py", run.stdout)

    def test_preview_uses_no_suites_or_reports(self):
        """Mock mode - Preserves the last project report"""
        self.write("tests/home/test_trap.py", IMPORT_TRAP)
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
        self.write("tests/my-project/test_report.py", source)
        self.write("tests/second/test_access.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertNotIn("\033", run.stderr)
        for count in ("1/3", "2/3", "3/3"):
            self.assertEqual(1, run.stderr.count(count), run.stderr)
        title = "My Project - Missing report - Identifies the file"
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
        self.write("tests/home/test_trap.py", IMPORT_TRAP)
        self.write("tests/test-runner/test_self.py", PASSING_TEST)
        self.write(
            "tools/test-runner/execution/project.py",
            IMPORT_TRAP,
        )

        run = self.run_tests("--self-test")

        self.assertEqual(0, run.returncode, run.stderr)
        self.assertRegex(run.stderr, r"Total: +1\n")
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

        self.write("tests/test-runner/test_self.py", PASSING_TEST)
        passed = self.run_tests("--self-test")
        self.assertEqual(0, passed.returncode)
        self.assertEqual(previous, self.report.read_bytes())

    def test_self_test_includes_nested_runner_tests(self):
        """Nested self-tests - Run with their parent suite"""
        self.write("tests/test-runner/test_self.py", PASSING_TEST)
        nested = "tests/test-runner/open-tofu/test_nested.py"
        self.write(nested, FAILING_TEST)

        run = self.run_tests("--self-test")

        self.assertEqual(1, run.returncode)
        self.assertIn("Simulated gateway failure", run.stderr)
        self.assertRegex(run.stderr, r"Total: +2\n")

    def test_self_test_import_exit_cannot_hide_later_failures(self):
        """Import exits early - Still reports later failures"""
        self.write(
            "tests/test-runner/test_self.py", "raise SystemExit(0)"
        )
        self.write("tests/test-runner/test_site.py", FAILING_TEST)

        run = self.run_tests("--self-test")

        self.assertEqual(1, run.returncode)
        self.assertIn("SystemExit", run.stderr)
        self.assertIn("Simulated gateway failure", run.stderr)
        self.assertFalse(self.report.exists())

    def test_invalid_selection_does_not_run_valid_sibling(self):
        """Invalid directory - Stops before running any test"""
        self.write("tests/home/test_trap.py", IMPORT_TRAP)

        run = self.run_tests("tests/home", "tests/missing")

        self.assertEqual(2, run.returncode)
        self.assertIn("tests/missing", run.stderr)
        self.assertNotIn("Simulated import failure", run.stderr)
        self.assertFalse(self.report.exists())

    def test_same_file_names_and_import_error_in_one_run(self):
        """Duplicate filenames - Keeps both results"""
        self.write("tests/first/test_ports.py", FAILING_TEST)
        self.write("tests/second/test_broken.py", IMPORT_TRAP)
        self.write("tests/third/test_ports.py", PASSING_TEST)
        self.write("tests/unselected/test_trap.py", IMPORT_TRAP)

        run = self.run_tests(
            "tests/second",
            "tests/third",
            "tests/first",
            "tests/third",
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
        self.write("tests/home/test_network.py", PASSING_TEST)
        self.write(".cache/test-runner", "Occupied")

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("test_network.py  PASS", run.stdout)
        expected = str(Path(".cache/test-runner/overview.md"))
        self.assertIn(expected, run.stderr)

    def test_changed_directory_cannot_redirect_the_next_suite(self):
        """Directory change - Starts next suite at the root"""
        self.write(
            "tests/home/test_first.py",
            'import os\nos.chdir("..")\n' + IMPORT_TRAP,
        )
        check_directory = """\
import unittest
from pathlib import Path

class DirectoryTests(unittest.TestCase):
    def test_runs_at_repository_root(self):
        repository = Path(__file__).resolve().parents[2]
        self.assertEqual(repository, Path.cwd())
"""
        self.write("tests/home/test_second.py", check_directory)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        location = Path("tests/home/test_first.py")
        self.assertIn(f"{location}:3", run.stdout)
        self.assertIn("test_second.py  PASS", run.stdout)
        self.assertTrue(self.report.exists())
        self.assertFalse((self.outside / "tests").exists())

    def test_invalid_syntax_points_to_the_source_line(self):
        """Syntax error - Identifies the source line"""
        file = Path("tests/home/test_invalid.py")
        self.write(file, "import unittest\nif :\n")
        self.write("tests/home/test_valid.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn(f"{file}:2", run.stdout)
        self.assertIn(f"{file}:2", self.report.read_text("utf-8"))
        self.assertIn("test_valid.py  PASS", run.stdout)

    def test_null_byte_points_to_the_broken_file(self):
        """Corrupt file - Identifies the source path"""
        source = Path("tests/test_corrupt.py")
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
        self.write("tests/a/test_site.py", FAILING_TEST + skip_later)
        self.write("tests/b/test_vlan.py", PASSING_TEST)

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
            "tests/test_home.py",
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
        self.write("tests/test_home.py", skipped)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("NO TESTS", run.stdout)
        self.assertIn("Router unavailable", run.stdout)

    def test_failed_import_leaves_no_partial_module(self):
        """Broken import - Discards the incomplete module"""
        self.write(
            "tests/a/test_router.py",
            'import unittest\nport = 22\n'
            'raise unittest.SkipTest("No router")',
        )
        self.write(
            "tests/b/test_vpn.py",
            "from tests.a.test_router import port\n" + PASSING_TEST,
        )

        run = self.run_tests()

        self.assertIn("test_vpn.py  SKIP", run.stdout)
        self.assertNotIn("test_project", run.stdout)

    def test_imported_cases_run_only_under_their_own_module(self):
        """Imported cases - Run once in the defining file"""
        alias = "\nRouter = ProjectTests\n"
        self.write("tests/a/test_router.py", PASSING_TEST + alias)
        self.write(
            "tests/b/test_vpn.py",
            "from tests.a.test_router import ProjectTests\n"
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
        self.write("tests/test-runner.sub/test_case.py", PASSING_TEST)
        self.write("tests/test-runner/sub/test_case.py", IMPORT_TRAP)

        run = self.run_tests()

        self.assertNotIn("Simulated import failure", run.stdout)
        self.assertIn("test-runner.sub", run.stdout)

    def test_current_source_wins_over_stale_bytecode(self):
        """Stale bytecode - Uses the current source"""
        file = Path("tests/test_cached.py")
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
        self.write("tests/test_async.py", coroutine)
        self.write("tests/test_generator.py", generator)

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
            self.write("tests/test_project.py", source)
            self.write("tests/test-runner/test_self.py", source)

            for arguments in ([], ["--self-test"]):
                with self.subTest(method=method, args=arguments):
                    run = self.run_tests(*arguments)
                    self.assertEqual(1, run.returncode)
                    self.assertIn(method, run.stdout + run.stderr)

    def test_async_case_actually_awaits_the_test(self):
        """Async test - Awaits the assertion"""
        test = FAILING_TEST.replace("def test", "async def test")
        test = test.replace("TestCase", "IsolatedAsyncioTestCase")
        self.write("tests/test_async.py", test)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        self.assertIn("Simulated gateway failure", run.stdout)

    def test_unreadable_directory_does_not_hide_siblings(self):
        """Unreadable directory - Runs accessible suites"""
        self.write("tests/denied/test_trap.py", IMPORT_TRAP)
        self.write("tests/home/test_ready.py", PASSING_TEST)
        denied = self.project / "tests/denied"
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
        self.write("tests/test_broken.py", broken)
        skip = "import unittest\nraise unittest.SkipTest(Broken())"
        broken_skip = broken.replace("raise Broken()", skip)
        self.write("tests/test_skip.py", broken_skip)
        message = r'raise ValueError("\udcff")'
        self.write("tests/test_message.py", message)
        self.write("tests/test_ready.py", PASSING_TEST)

        run = self.run_tests()

        self.assertEqual(1, run.returncode)
        report = self.report.read_text(encoding="utf-8")
        for output in (run.stdout, report):
            self.assertIn("Broken", output)
            self.assertIn(r"\udcff", output)
            self.assertIn("test_project", output)
