import unittest
from io import BytesIO

from discovery.manifests import Target
from discovery.paths import SCENARIOS
from execution.worker import LaunchPermission

from .scenario_project import AVAILABLE, ScenarioProject


class LaunchPermissionTests(unittest.TestCase):
    def test_refuse_malformed_disk_grants(self):
        path = SCENARIOS / "test_disk.py"
        target = Target(path, "Check.test_boot", (), 10, 8, 20)
        for reply in (
            b'+',
            b'D"/runs/test"\n',
            b'D["/runs/test",1]\n',
            b'D["/runs/test",1,2,3]\n',
            b'D["/runs/test",1,2]',
            b'D[null,1,2]\n',
            b'D["runs/test",1,2]\n',
            b'D["/runs/../test",1,2]\n',
            b'D["/runs/\\u0000",1,2]\n',
            b'D["/runs/test",false,2]\n',
            b'D["/runs/test",1,true]\n',
            b'D["/runs/test",-1,2]\n',
            b'D["/runs/test",1,0]\n',
            b'D["/runs/test",1,-2]\n',
            b'D["/runs/test",1,2.0]\n',
            b'Dinvalid\n',
        ):
            with self.subTest(reply=reply):
                grants = BytesIO(reply)
                lease = LaunchPermission(lambda *args: True, grants)

                with self.assertRaisesRegex(RuntimeError, "refused"):
                    lease.reserve(target)


class WorkerTests(ScenarioProject):
    def test_shared_fixtures_and_user_skip(self):
        path = SCENARIOS / "test_shared.py"
        self.write(path, """\
unittest.addModuleCleanup(Path("clean").touch)

class Shared(Scenario):
    @classmethod
    def setUpClass(cls):
        Path("setup").touch(exist_ok=False)

    def test_first(self):
        self.require_scenarios()
        Path("first").touch()

    def test_skip(self):
        Path("skip").touch()

    def test_last(self):
        self.assertTrue(Path("first").exists())
        self.assertFalse(Path("clean").exists())
""")
        first = Target(path, "Shared.test_first", (), 70, 40)
        skip = Target(path, "Shared.test_skip", (), 200, 200)
        last = Target(path, "Shared.test_last", (), 40, 70)

        results = self.execute(first, skip, last, ready=(first, last))
        self.assertEqual("PASS", results[path].summary())
        self.assertEqual(2, self.progress.summary.passed)
        self.assertTrue((self.root / "clean").exists())
        self.assertFalse((self.root / "skip").exists())

    def test_unittest_failures_steps_and_skip_survive_transport(self):
        fail = self.scenario("failure", """\
with self.step("Look for expected message"):
    self.fail("missing message")
""")
        skip = self.scenario("skip", "self.skipTest('absent')")

        results = self.execute(fail, skip)
        failure, = results[fail.path].children
        step, = failure.children
        self.assertEqual("FAIL", step.summary())
        self.assertIn("missing message", step.messages[0])
        self.assertIn("Look for expected", self.display.getvalue())
        self.assertEqual("ERROR", results[skip.path].summary())
        self.assertEqual(1, self.progress.summary.failed)
        self.assertEqual(1, self.progress.summary.errors)

    def test_refuses_unregistered_suite_before_running_any_case(self):
        target = self.scenario("wrong", "Path('ran').touch()")
        self.write(target.path, """\
class Changed(Scenario):
    def test_wrong(self):
        Path('ran').touch()
""")

        results = self.execute(target)
        self.assertEqual("ERROR", results[target.path].summary())
        log = self.display.getvalue()
        self.assertIn("unregistered scenario", log)
        self.assertFalse((self.root / "ran").exists())

    def test_setup_error_blocks_case_without_pending_lab(self):
        target = self.scenario("setup", "pass")
        self.write(target.path, """\
class Check(Scenario):
    @classmethod
    def setUpClass(cls):
        raise RuntimeError("no synthetic fixture")

    def test_action(self):
        Path("ran").touch()
""")

        results = self.execute(target)
        file = results[target.path]
        self.assertEqual("ERROR", file.summary())
        self.assertEqual("BLOCKED", file.children[0].status)
        self.assertIn("no synthetic fixture", self.display.getvalue())
        self.assertEqual(0, self.progress.summary.total)
        self.assertEqual(1, self.progress.summary.outside_errors)
        self.assertFalse(self.lease.pending)
        self.assertFalse((self.root / "ran").exists())

    def test_validate_skipped_cases_before_deferring_cleanup(self):
        target = self.scenario("duplicate", "pass")
        skipped = Target(target.path, "Check.test_skip", (), 200, 10)
        self.write(target.path, """\
unittest.addModuleCleanup(Path("clean").touch)

class Check(Scenario):
    def test_action(self):
        Path("ran").touch()

    def test_skip(self):
        Path("ran").touch()

def load_tests(loader, suite, pattern):
    suite.addTest(Check("test_skip"))
    return suite
""")

        results = self.execute(target, skipped, ready=(target,))
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertIn("duplicate scenario", self.display.getvalue())
        self.assertFalse((self.root / "ran").exists())
        self.assertTrue((self.root / "clean").exists())

    def test_interrupt_stops_next_case_in_same_worker(self):
        target = self.scenario("cancel", "pass")
        other = Target(target.path, "Check.test_more", (), 10, 10)
        self.write(target.path, """\
class Check(Scenario):
    def test_action(self):
        self.before_boot()

    def test_more(self):
        Path("ran").touch()
""")

        def interrupt():
            if self.lease.pending:
                raise KeyboardInterrupt
            return AVAILABLE

        with self.assertRaises(KeyboardInterrupt):
            self.execute(target, other, measure=interrupt)
        self.assertFalse((self.root / "ran").exists())

    def test_worker_interruption_reaches_parent(self):
        target = self.scenario(
            "interrupted",
            'raise KeyboardInterrupt("synthetic interrupt")',
            memory=100,
        )
        other = self.scenario("next", 'Path("other").touch()')

        with self.assertRaises(KeyboardInterrupt) as caught:
            self.execute(target, other)
        results = caught.exception.results
        self.assertEqual("synthetic interrupt", str(caught.exception))
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertFalse((self.root / "other").exists())

    def test_interruption_with_pending_cleanup_keeps_evidence(self):
        target = self.scenario("pending", """\
self.before_boot()
cause = RuntimeError("Worker still running")
raise KeyboardInterrupt("cleanup unknown") from cause
""")

        with self.assertRaises(KeyboardInterrupt) as caught:
            self.execute(target)
        self.assertIn("cleanup unknown", str(caught.exception))
        self.assertIn("Worker still running", self.stderr.getvalue())
        self.assertEqual({target}, self.lease.pending)
        self.assertIn("disposal unconfirmed", self.display.getvalue())
