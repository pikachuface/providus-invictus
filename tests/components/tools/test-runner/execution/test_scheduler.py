import os
import signal
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from discovery.manifests import Target
from execution import scheduler
from execution.capacity import Capacity, CapacityError
from execution.guest_storage import visible_mount_id
from results.result_tree import build_tree

from .scenario_project import AVAILABLE, ScenarioProject


class DiskLaunchTests(ScenarioProject):
    def setUp(self):
        super().setUp()
        self.ssd = self.root / "ssd"
        self.ssd.mkdir()
        self.directory = self.ssd / "runs/synthetic"
        self.mounts = self.root / "mountinfo"
        mount_id = visible_mount_id(self.ssd)
        self.mounts.write_text(
            f"{mount_id} 1 8:1 /bind {self.ssd} rw - ext4 /dev/x rw\n"
        )
        mount = patch("execution.guest_storage.MOUNTS", self.mounts)
        mount.start()
        self.addCleanup(mount.stop)
        self.budget = replace(
            AVAILABLE, storage_mib=28,
            guest_disk_mib=28, guest_shares_scratch=True,
        )

    def disk_case(self, body):
        target = self.scenario("disk", body, storage=8)
        return replace(target, guest_disk_mib=20)

    def launch(self, *targets, measure=None):
        return self.execute(
            *targets, guest_root=self.ssd,
            measure=measure or (lambda: self.budget),
        )

    def serial_cases(self):
        first = self.disk_case("pass")
        second = Target(first.path, "Check.test_other", (), 10, 28)
        self.write(first.path, """\
import atexit

class Check(Scenario):
    def test_action(self):
        self.assertIsNone(self.guest_directory_identity)
        folder = self.before_boot()
        self.assertEqual(Path.cwd() / "ssd/runs/synthetic", folder)
        self.assertEqual(0o700, folder.stat().st_mode & 0o777)
        info = folder.stat()
        identity = (info.st_dev, info.st_ino)
        self.assertEqual(identity, self.guest_directory_identity)
        disk = folder / "first"
        disk.touch()
        self.disposed()
        self.assertIsNone(self.guest_directory_identity)

        self.assertEqual(folder, self.before_boot())
        self.assertEqual(identity, self.guest_directory_identity)
        self.assertTrue(disk.exists())
        self.disposed()

        def check_exit():
            if disk.exists():
                Path("exit").touch()

        atexit.register(check_exit)

    def test_other(self):
        # Scratch can overlap the retained disk before any grant.
        (Path(os.environ["TMPDIR"]) / "scratch").touch()
        self.assertTrue(Path("ssd/runs/synthetic/first").is_file())
        self.assertIsNone(self.before_boot())
        self.assertIsNone(self.guest_directory_identity)
        self.disposed()
""")
        return first, second

    def test_retained_disk_and_scratch_must_fit_before_start(self):
        first, second = self.serial_cases()
        budget = replace(
            self.budget, storage_mib=47, guest_disk_mib=47
        )

        results = self.launch(first, second, measure=lambda: budget)
        self.assertEqual("ERROR", results[first.path].summary())
        text = self.display.getvalue()
        self.assertIn("required 48 MiB, available 47 MiB", text)
        self.assertFalse(self.lease.reserved)
        self.assertEqual(0, self.progress.summary.total)
        self.assertFalse(self.directory.parent.exists())

    def test_serial_grants_share_one_private_directory(self):
        first, second = self.serial_cases()
        budget = replace(
            self.budget, storage_mib=48, guest_disk_mib=48
        )

        results = self.launch(first, second, measure=lambda: budget)
        self.assertEqual(
            "PASS", build_tree(results).summary(),
            self.display.getvalue(),
        )
        self.assertEqual(2, self.progress.summary.passed)
        self.assertTrue((self.root / "exit").exists())
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.lease.pending)

    def test_shortfall_before_grant_creates_no_directory(self):
        target = self.disk_case("""\
self.before_boot()
Path("launched").touch()
self.disposed()
""")

        def measure():
            if self.lease.pending:
                return replace(
                    self.budget, storage_mib=27, guest_disk_mib=27
                )
            return self.budget

        results = self.launch(target, measure=measure)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertFalse((self.root / "launched").exists())
        self.assertFalse(self.directory.parent.exists())
        self.assertFalse(self.lease.pending)

    def test_idle_shortfall_reports_one_shared_budget(self):
        target = self.disk_case("pass")
        budget = replace(
            self.budget, storage_mib=27, guest_disk_mib=27
        )

        results = self.launch(target, measure=lambda: budget)
        self.assertEqual("ERROR", results[target.path].summary())
        text = self.display.getvalue()
        self.assertIn("required 28 MiB, available 27 MiB", text)
        self.assertEqual(1, text.count("27 MiB"))
        self.assertFalse(self.lease.reserved)

    def test_read_only_guest_bind_reports_zero_guest_space(self):
        target = self.disk_case("pass")
        budget = replace(
            self.budget, storage_mib=80, guest_disk_mib=0
        )

        results = self.launch(target, measure=lambda: budget)
        self.assertEqual("ERROR", results[target.path].summary())
        text = self.display.getvalue()
        scratch = "Scratch required 8 MiB, available 80 MiB"
        guest = "Guest disk required 20 MiB, available 0 MiB"
        self.assertIn(scratch, text)
        self.assertIn(guest, text)
        self.assertFalse(self.lease.reserved)

    def use_default_interrupt_handler(self):
        handler = signal.default_int_handler
        previous = signal.signal(signal.SIGINT, handler)
        self.addCleanup(signal.signal, signal.SIGINT, previous)

    def test_interrupt_during_disk_setup_refuses_grant(self):
        target = self.disk_case("""\
(self.before_boot() / "disk").touch()
Path("granted").touch()
self.disposed()
""")
        self.use_default_interrupt_handler()
        storage = scheduler.GuestStorage
        prepare = storage.prepare

        def interrupt(disks):
            signal.raise_signal(signal.SIGINT)
            return prepare(disks)

        with patch.object(storage, "prepare", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.launch(target)
        self.assertFalse((self.root / "granted").exists())
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.lease.pending)

    def test_interrupt_allows_disk_disposal_but_no_relaunch(self):
        target = self.disk_case("""\
(self.before_boot() / "disk").touch()
self.disposed()
with self.assertRaisesRegex(RuntimeError, "Scenario launch refused"):
    self.before_boot()
""")
        grant = scheduler.Worker.grant
        clock = patch.object(
            scheduler, "monotonic", wraps=scheduler.monotonic
        )

        def interrupt(worker, directory):
            grant(worker, directory)
            # Disposal arrives one second before the disk drain ends.
            elapsed = scheduler.DISK_DRAIN_SECONDS - 1
            pipe = worker.process.stdin
            now.side_effect = lambda: elapsed if pipe.closed else 0
            raise KeyboardInterrupt

        with clock as now, patch.object(
            scheduler.Worker, "grant", interrupt
        ):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.launch(target)
        case, = caught.exception.results[target.path].children
        self.assertEqual(
            "PASS", case.summary(), self.display.getvalue()
        )
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.lease.pending)

    def test_interrupt_after_disk_cleanup_releases_marker_once(self):
        target = self.disk_case("""\
(self.before_boot() / "disk").touch()
self.disposed()
""")
        self.use_default_interrupt_handler()
        storage = scheduler.GuestStorage
        cleanup = storage.cleanup

        def interrupt(disks):
            cleanup(disks)
            signal.raise_signal(signal.SIGINT)

        with patch.object(storage, "cleanup", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.launch(target)
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.lease.pending)
        text = self.display.getvalue()
        self.assertNotIn("cleanup unconfirmed", text)

    def test_unsent_grant_cleans_after_confirmed_worker_exit(self):
        target = self.disk_case("""\
self.before_boot()
Path("launched").touch()
""")
        send = scheduler.Worker.permit

        def refuse(worker, code):
            if code.startswith(b"D"):
                self.assertTrue(self.directory.is_dir())
                raise BrokenPipeError("Synthetic lost grant")
            send(worker, code)

        with patch.object(scheduler.Worker, "permit", refuse):
            results = self.launch(target)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertIn("Synthetic lost grant", self.display.getvalue())
        self.assertFalse((self.root / "launched").exists())
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.lease.pending)

    def test_confirmed_failure_releases_disks(self):
        target = self.disk_case("""\
(self.before_boot() / "disk").touch()
self.disposed()
self.fail("synthetic failure")
""")
        results = self.launch(target)
        self.assertEqual("FAIL", results[target.path].summary())
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.lease.pending)

    def test_missing_disposal_retains_disk_and_marker(self):
        self.check_retained("pass")

    def test_exit_after_disposal_without_result_retains_disk(self):
        self.check_retained("self.disposed()\nos._exit(1)")

    def test_unmount_before_cleanup_retains_disk_and_marker(self):
        self.check_retained(
            'self.disposed()\nPath("mountinfo").write_text("")'
        )

    def test_grant_identifies_the_directory_pinned_at_prepare(self):
        target = self.disk_case("""\
folder = self.before_boot()
self.assertEqual(Path.cwd() / "ssd/runs/synthetic", folder)
original = folder.with_name("moved").stat()
identity = (original.st_dev, original.st_ino)
self.assertEqual(identity, self.guest_directory_identity)
self.disposed()
""")
        storage = scheduler.GuestStorage
        prepare = storage.prepare
        moved = self.directory.with_name("moved")

        def replace_before_grant(disks):
            folder = prepare(disks)
            (folder / "original").touch()
            folder.rename(moved)
            folder.mkdir(mode=0o700)
            (folder / "foreign").touch()
            return folder

        with patch.object(storage, "prepare", replace_before_grant):
            results = self.launch(target)

        report = results[target.path]
        self.assertEqual(
            "PASS", report.children[0].summary(),
            self.display.getvalue(),
        )
        self.assertEqual("ERROR", report.summary())
        messages = "\n".join(report.messages)
        self.assertIn("Worker cleanup unconfirmed", messages)
        self.assertEqual({target}, self.lease.pending)
        self.assertTrue((moved / "original").is_file())
        self.assertTrue((self.directory / "foreign").is_file())

    def test_swapped_path_refuses_reuse_and_retains_both(self):
        target = self.disk_case("""\
folder = self.before_boot()
(folder / "original").touch()
self.disposed()
folder.rename(folder.with_name("moved"))
folder.mkdir(mode=0o700)
(folder / "foreign").touch()
self.before_boot()
Path("reused").touch()
self.disposed()
""")
        results = self.launch(target)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertFalse((self.root / "reused").exists())
        moved = self.directory.with_name("moved")
        self.assertTrue((moved / "original").exists())
        self.assertTrue((self.directory / "foreign").exists())
        self.assertEqual({target}, self.lease.pending)
        self.assertIn(str(self.directory), self.display.getvalue())

    def test_unsafe_entry_prevents_partial_cleanup(self):
        self.check_retained(
            'self.disposed()\n(folder / "link").symlink_to("disk")'
        )

    def check_retained(self, ending):
        target = self.disk_case("""\
folder = self.before_boot()
(folder / "disk").touch()
""" + ending)
        results = self.launch(target)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertEqual({target}, self.lease.pending)
        self.assertTrue((self.directory / "disk").exists())
        self.assertIn(str(self.directory), self.display.getvalue())


class SchedulerTests(ScenarioProject):
    def test_only_a_granted_disk_launch_extends_the_drain(self):
        single = self.scenario("diskless", "pass")
        diskless = self.scenario("mixed", "pass")
        disk = replace(
            diskless, case="Check.test_disk", guest_disk_mib=20
        )
        targets = [single, diskless, disk]
        running = list(scheduler.groups(
            targets, targets, self.root, self.root, "synthetic"
        ))
        standalone, mixed = running

        standalone.active = single.case
        standalone.launch = "granted"
        mixed.active = disk.case
        mixed.launch = "requested"
        self.assertEqual(
            scheduler.DRAIN_SECONDS, scheduler.drain_seconds(running)
        )

        standalone.launch = None
        mixed.launch = "granted"
        mixed.owns_lab = True
        self.assertEqual(
            scheduler.DISK_DRAIN_SECONDS,
            scheduler.drain_seconds(running),
        )

        mixed.launch = None
        self.assertEqual(
            scheduler.DRAIN_SECONDS, scheduler.drain_seconds(running)
        )

        mixed.active = diskless.case
        mixed.launch = "granted"
        self.assertEqual(
            scheduler.DRAIN_SECONDS, scheduler.drain_seconds(running)
        )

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
