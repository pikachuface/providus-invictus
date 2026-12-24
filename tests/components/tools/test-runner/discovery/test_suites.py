import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from discovery import suites


REGISTER_FIXTURE = """\
import unittest
from pathlib import Path

fixture = Path(__file__).with_suffix(".txt")
fixture.touch(exist_ok=False)
unittest.addModuleCleanup(fixture.unlink)
"""

FIXTURE_TEST = REGISTER_FIXTURE + """
class FixtureTests(unittest.TestCase):
    def test_fixture(self):
        self.assertTrue(fixture.exists())
"""


class ModuleCleanupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        repository = patch.object(suites, "REPOSITORY", self.root)
        repository.start()
        self.addCleanup(repository.stop)
        sys.path.insert(0, str(self.root))
        self.addCleanup(sys.path.remove, str(self.root))

    def load(self, name, source=FIXTURE_TEST, **options):
        path = Path(f"{self.root.name}_{name}.py")
        (self.root / path).write_text(source, encoding="utf-8")
        self.addCleanup(sys.modules.pop, path.stem, None)
        return suites.load_suite(path, **options)

    def fixture(self, name):
        return self.root / f"{self.root.name}_{name}.txt"

    def test_preloaded_files(self):
        """Two files counted first - Each keeps its own fixture."""
        first = self.load("first")
        second = self.load("second")
        total = first.countTestCases() + second.countTestCases()
        self.assertEqual(2, total)

        result = unittest.TestResult()
        first.run(result=result)
        self.assertEqual(1, result.testsRun)
        self.assertEqual([], result.errors + result.failures)
        self.assertFalse(self.fixture("first").exists())
        self.assertTrue(self.fixture("second").exists())

        result = unittest.TestResult()
        second.run(result=result)
        self.assertEqual(1, result.testsRun)
        self.assertEqual([], result.errors + result.failures)
        self.assertFalse(self.fixture("second").exists())

    def test_abandon_restores_setup_and_keeps_outer_cleanups(self):
        """Abandoned module - Only its own callbacks run once"""
        source = FIXTURE_TEST + """
def setUpModule():
    raise AssertionError("Unexpected setup")

original_setup = setUpModule
"""
        pending = []
        self.load("abandoned", source, on_abandon=pending.append)
        module = sys.modules[f"{self.root.name}_abandoned"]
        fixture = self.fixture("abandoned")
        self.assertTrue(fixture.exists())

        with suites.isolated_module_cleanups():
            outer = []
            unittest.addModuleCleanup(outer.append, "done")
            abandon, = pending
            abandon()
            self.assertFalse(fixture.exists())
            self.assertIs(module.original_setup, module.setUpModule)
            abandon()
            self.assertEqual([], outer)
        self.assertEqual(["done"], outer)

    def test_abandon_after_normal_teardown_does_not_repeat_it(self):
        """Executed module - unittest already released the fixture"""
        pending = []
        suite = self.load("ready", on_abandon=pending.append)

        result = unittest.TestResult()
        suite.run(result=result)
        self.assertTrue(result.wasSuccessful(), result.errors)
        self.assertFalse(self.fixture("ready").exists())

        replacement = self.fixture("ready")
        replacement.touch()
        abandon, = pending
        abandon()
        self.assertTrue(replacement.exists())

    def test_combined_suite(self):
        """Combined suite - Each fixture lasts through its test."""
        group = unittest.TestSuite([
            self.load("first"),
            self.load("second"),
        ])

        result = unittest.TestResult()
        group.run(result=result)

        self.assertEqual(2, result.testsRun)
        self.assertEqual([], result.errors + result.failures)
        self.assertFalse(self.fixture("first").exists())
        self.assertFalse(self.fixture("second").exists())

    def test_setup_failure(self):
        """Failed setup - Its cleanup runs before fixture removal."""
        source = FIXTURE_TEST + """
def setUpModule():
    unittest.addModuleCleanup(fixture.read_bytes)
    raise RuntimeError("setup failed")
"""
        suite = self.load("broken_setup", source)

        result = unittest.TestResult()
        suite.run(result=result)

        self.assertEqual(0, result.testsRun)
        error, = result.errors
        self.assertIn("setup failed", error[1])
        self.assertFalse(self.fixture("broken_setup").exists())

    def test_failed_import(self):
        """Failed import - Only its own fixture is removed."""
        ready = self.load("ready")
        broken = REGISTER_FIXTURE + 'raise RuntimeError("broken")'

        with self.assertRaisesRegex(RuntimeError, "broken"):
            self.load("broken", broken)

        self.assertFalse(self.fixture("broken").exists())
        self.assertTrue(self.fixture("ready").exists())
        ready.run(result=unittest.TestResult())

    def test_empty_module(self):
        """Empty module - Its fixture needs no test to release it."""
        empty = self.load("empty", REGISTER_FIXTURE)

        self.assertEqual(0, empty.countTestCases())
        self.assertFalse(self.fixture("empty").exists())

    def test_partial_selection_never_bypasses_suite_guards(self):
        """Keep custom suites intact or reject before running cases"""
        source = FIXTURE_TEST + """
    def test_large(self):
        pass

class Gate(unittest.TestSuite):
    def run(self, result, debug=False):
        raise RuntimeError("prerequisite missing")

def guarded(tests):
    tests.run = Gate().run
    return tests

def load_tests(loader, tests, pattern):
    return """
        small = "FixtureTests.test_fixture"
        large = "FixtureTests.test_large"
        wrappers = {
            "outer": "Gate(tests)",
            "nested": "unittest.TestSuite([Gate(tests)])",
            "instance": "guarded(tests)",
            "inside": "unittest.TestSuite([guarded(tests)])",
        }
        for name, wrapper in wrappers.items():
            with self.subTest(wrapper=wrapper):
                path = Path(f"{self.root.name}_{name}.py")
                targets = [
                    SimpleNamespace(path=path, case=small),
                    SimpleNamespace(path=path, case=large),
                ]
                pending = []
                options = {
                    "scenario_targets": targets,
                    "on_abandon": pending.append,
                }

                with self.assertRaisesRegex(
                    ValueError, "custom suite"
                ):
                    self.load(
                        name, source + wrapper,
                        admitted_cases={small}, **options,
                    )
                self.assertEqual([], pending)
                self.assertFalse(self.fixture(name).exists())

                sys.modules.pop(path.stem)
                suite = self.load(
                    name, source + wrapper,
                    admitted_cases={small, large}, **options,
                )
                abandon, = pending
                self.addCleanup(abandon)
                result = unittest.TestResult()
                with self.assertRaisesRegex(
                    RuntimeError, "prerequisite missing"
                ):
                    suite.run(result)
                self.assertEqual(0, result.testsRun)
                abandon()
                self.assertFalse(self.fixture(name).exists())
