import os
from pathlib import Path
from unittest.mock import patch

from discovery.manifests import Target
from execution.capacity import Capacity, CapacityError
from results.result_tree import build_tree

from .scenario_project import AVAILABLE, ScenarioProject


class SchedulerTests(ScenarioProject):
    def test_notice_precedes_completion_once_per_case(self):
        """A paused case can see its own start notice."""
        first = self.scenario("paused", "pass")
        second = Target(first.path, "Check.test_more", (), 10, 10)
        self.write(first.path, """\
class Check(Scenario):
    def test_action(self):
        self.wait_for_notice()

    def test_more(self):
        self.wait_for_notice()

    def wait_for_notice(self):
        deadline = time.monotonic() + 3
        while self._testMethodName not in Path("log").read_text():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
""")
        log = self.root / "log"
        with log.open("w", encoding="utf-8") as self.display:
            results = self.execute(first, second)

        text = log.read_text(encoding="utf-8")
        self.assertEqual("PASS", results[first.path].summary(), text)
        for target in (first, second):
            notice = f"Started {target.path}  {target.case}"
            self.assertEqual(1, text.count(notice))
            self.assertLess(text.index(notice), text.index("1/2"))
        self.assertNotIn("\033", text)

    def test_independent_processes_overlap_and_report_in_order(self):
        body = """\
Path('{own}').write_text(str(os.getpid()))
deadline = time.monotonic() + 5
while not Path('{other}').exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
print('stdout {own}')
print('stderr {own}', file=sys.stderr)
"""
        slow = body.format(own="first", other="second")
        fast = body.format(own="second", other="first")
        first = self.scenario("first", slow + "time.sleep(0.1)\n")
        second = self.scenario("second", fast)

        results = self.execute(first, second)
        self.assertEqual([first.path, second.path], list(results))
        self.assertEqual("PASS", build_tree(results).summary())
        self.assertEqual(2, self.progress.summary.passed)
        pids = {
            (self.root / name).read_text()
            for name in ("first", "second")
        }
        self.assertEqual(2, len(pids))
        self.assertNotIn(str(os.getpid()), pids)
        self.assertEqual(
            "stdout first\nstdout second\n", self.stdout.getvalue()
        )
        self.assertEqual(
            "stderr first\nstderr second\n", self.stderr.getvalue()
        )

    def test_components_never_run_in_workers(self):
        component = Target(
            Path("tests/components/test_x.py"), None, (), 0, 0
        )
        with self.assertRaises(ValueError):
            self.execute(component)

    def test_fill_gap_while_heavy_file_waits_for_storage(self):
        first = self.scenario("first", """\
deadline = time.monotonic() + 5
while not Path("light").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
Path("complete").touch()
""", memory=70, storage=60)
        heavy = self.scenario("heavy", """\
self.assertTrue(Path("complete").exists())
""", memory=20, storage=50)
        light = self.scenario(
            "light", 'Path("light").touch()', memory=30, storage=40
        )

        results = self.execute(first, heavy, light)
        self.assertEqual("PASS", build_tree(results).summary())
        self.assertEqual([first, light, heavy], self.lease.reserved)
        self.assertFalse(self.lease.pending)

    def test_remeasure_at_idle_and_stop_on_shortfall(self):
        first = self.scenario("first", "pass", memory=100)
        second = self.scenario("second", 'Path("bad").touch()')

        def measure():
            if self.lease.reserved and not self.lease.pending:
                return Capacity(1, 100, 100)
            return AVAILABLE

        results = self.execute(first, second, measure=measure)
        self.assertEqual("PASS", results[first.path].summary())
        self.assertEqual("ERROR", results[second.path].summary())
        self.assertIn("1 MiB RAM", self.display.getvalue())
        self.assertEqual([first], self.lease.reserved)
        self.assertFalse((self.root / "bad").exists())

    def test_unknown_capacity_never_starts_workers(self):
        def unknown():
            raise CapacityError("Synthetic probe failure")

        target = self.scenario("unknown", "pass")
        results = self.execute(target, measure=unknown)
        self.assertEqual("ERROR", results[target.path].summary())
        log = self.display.getvalue()
        self.assertIn("Synthetic probe failure", log)
        self.assertFalse(self.lease.reserved)

    def repeat_launch(self):
        return self.scenario("twice", """\
for name in ("first", "second"):
    self.before_boot()
    Path(name).touch()
    self.disposed()
""")

    def test_each_launch_needs_fresh_permission(self):
        target = self.repeat_launch()

        def measure():
            if (self.root / "first").exists():
                return Capacity(1, 100, 100)
            return AVAILABLE

        results = self.execute(target, measure=measure)
        self.assertTrue((self.root / "first").exists())
        self.assertFalse((self.root / "second").exists())
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertFalse(self.lease.pending)

    def test_confirmed_repeat_launch_releases_case_once(self):
        target = self.repeat_launch()
        results = self.execute(target)
        self.assertEqual("PASS", results[target.path].summary())
        self.assertTrue((self.root / "second").exists())
        self.assertEqual([target], self.lease.reserved)
        self.assertFalse(self.lease.pending)

    def test_missing_disposal_blocks_both_following_launches(self):
        broken = self.scenario("broken", """\
self.before_boot()
Path("first").touch()
self.before_boot()
Path("second").touch()
""", memory=100)
        other = self.scenario("other", 'Path("other").touch()')

        results = self.execute(broken, other)
        self.assertEqual("ERROR", results[broken.path].summary())
        self.assertIn("disposal unconfirmed", self.display.getvalue())
        self.assertEqual(1, self.progress.summary.errors)
        case, = results[broken.path].children
        self.assertEqual("ERROR", case.summary())
        self.assertTrue((self.root / "first").exists())
        self.assertFalse((self.root / "second").exists())
        self.assertFalse((self.root / "other").exists())
        self.assertEqual({broken}, self.lease.pending)

    def test_interrupt_during_launch_drains_disposal(self):
        active = self.scenario("active", """\
deadline = time.monotonic() + 5
while not Path("peer-ready").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
self.before_boot()
Path("active").touch()
deadline = time.monotonic() + 5
while not Path("cancelled").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
Path("cleanup").touch()
self.disposed()
""")
        other = self.scenario("other", """\
Path("peer-ready").touch()
deadline = time.monotonic() + 5
while not Path("active").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
self.before_boot()
Path("other").touch()
self.disposed()
""")
        queued = self.scenario("queued", "pass", memory=100)

        def interrupt():
            if (self.root / "active").exists():
                (self.root / "cancelled").touch()
                raise KeyboardInterrupt
            return AVAILABLE

        with self.assertRaises(KeyboardInterrupt):
            self.execute(active, other, queued, measure=interrupt)
        self.assertTrue((self.root / "cleanup").exists())
        self.assertFalse((self.root / "other").exists())
        self.assertNotIn(queued, self.lease.reserved)
        self.assertNotIn(active, self.lease.pending)

    def test_wait_for_worker_result_even_after_disposal(self):
        first = self.scenario("first", """\
self.before_boot()
Path("first").touch()
self.disposed()
time.sleep(0.3)
os._exit(1)
""")
        second = self.scenario("second", """\
deadline = time.monotonic() + 5
while not Path("first").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
self.before_boot()
Path("second").touch()
self.disposed()
""")

        results = self.execute(first, second)
        self.assertEqual("ERROR", results[first.path].summary())
        self.assertIn(first, self.lease.pending)
        self.assertFalse((self.root / "second").exists())

    def test_grant_accounts_for_case_within_group(self):
        first = self.scenario("group", "pass", memory=90)
        second = Target(first.path, "Check.test_light", (), 20, 10)
        self.write(first.path, """\
class Check(Scenario):
    def test_action(self):
        Path("heavy").touch()

    def test_light(self):
        self.before_boot()
        Path("light").touch()
        self.disposed()
""")

        def measure():
            if (self.root / "heavy").exists():
                return Capacity(30, 100, 100)
            return AVAILABLE

        results = self.execute(first, second, measure=measure)
        self.assertEqual("PASS", results[first.path].summary())
        self.assertTrue((self.root / "light").exists())

    def test_exclusive_wait_does_not_consume_silence_deadline(self):
        owner = self.scenario("owner", """\
deadline = time.monotonic() + 5
while not Path("peer").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
for attempt in range(12):
    self.before_boot()
    Path("busy").touch()
    time.sleep(0.15)
    self.disposed()
Path("released").touch()
""")
        peer = self.scenario("peer", """\
Path("peer").touch()
deadline = time.monotonic() + 5
while not Path("busy").exists():
    self.assertLess(time.monotonic(), deadline)
    time.sleep(0.01)
self.before_boot()
self.assertTrue(Path("released").exists())
self.disposed()
""")
        with patch("execution.worker_process.SILENCE_SECONDS", 1.5):
            results = self.execute(owner, peer)
        self.assertEqual("PASS", build_tree(results).summary())
        self.assertEqual(2, self.progress.summary.passed)
        self.assertFalse(self.lease.pending)
