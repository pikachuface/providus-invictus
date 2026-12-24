import os
import unittest
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from execution import capacity, guest_storage


def scenario(case, memory, storage, guest=0):
    return SimpleNamespace(
        path=Path("tests/scenarios/test_lab.py"),
        case=f"Lab.{case}",
        memory_mib=memory,
        storage_mib=storage,
        guest_disk_mib=guest,
    )


def shared_budget(available):
    return capacity.Capacity(
        100, available, 1,
        guest_disk_mib=available,
        guest_shares_scratch=True,
    )


class Terminal(StringIO):
    def isatty(self):
        return True


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.small = scenario("small", 40, 10)
        self.large = scenario("large", 101, 51)
        self.disk = scenario("disk", 10, 52)
        self.targets = (self.small, self.large, self.disk)
        self.budget = capacity.Capacity(100, 50, 1)
        self.output = Terminal()

    def check_targets(self, stream, *readings):
        return capacity.preflight(
            iter(self.targets),
            measure=Mock(side_effect=readings or [self.budget]),
            stdin=stream,
            stderr=self.output,
        )

    def test_pipe_cannot_authorise_skipping(self):
        pipe = StringIO("skip\n")

        decision = self.check_targets(pipe)
        self.assertTrue(decision.stopped)
        self.assertTrue(decision.incomplete)
        self.assertEqual((), decision.ready)
        self.assertEqual((), decision.skipped)
        self.assertEqual(0, pipe.tell())
        report = self.output.getvalue()
        self.assertIn("tests/scenarios/test_lab.py", report)
        self.assertIn("Lab.large", report)
        self.assertIn("Lab.disk", report)
        self.assertNotIn("Lab.small", report)
        self.assertIn("non-interactive", report)

    def test_hidden_prompt_cannot_request_approval(self):
        self.output = StringIO()
        terminal = Terminal("skip\n")

        decision = self.check_targets(terminal)
        self.assertTrue(decision.stopped)
        self.assertEqual(0, terminal.tell())
        self.assertEqual((), decision.skipped)

    def test_component_file_does_not_need_a_case_name(self):
        component = scenario("component", 101, 0)
        component.case = None
        component.path = Path("tests/components/test_module.py")
        self.targets = [component]

        decision = self.check_targets(Terminal("skip\n"))
        skipped, = decision.skipped
        self.assertIs(component, skipped.target)
        report = self.output.getvalue()
        self.assertIn(str(component.path), report)
        self.assertNotIn("None", report)

    def test_only_explicit_skip_records_each_shortage(self):
        decision = self.check_targets(Terminal("s\nskip\n"))
        self.assertFalse(decision.stopped)
        self.assertTrue(decision.incomplete)
        self.assertEqual((self.small,), decision.ready)
        large, disk = decision.skipped
        self.assertIs(self.large, large.target)
        self.assertIs(self.disk, disk.target)
        self.assertIn(
            "SKIPPED BY USER - NOT ENOUGH RAM", large.message
        )
        self.assertIn("required 101 MiB, available 100 MiB",
                      large.message)
        self.assertIn("required 51 MiB, available 50 MiB",
                      large.message)
        self.assertIn("NOT ENOUGH STORAGE", disk.message)
        self.assertIn("required 52 MiB, available 50 MiB",
                      disk.message)
        self.assertNotIn("RAM", disk.message)

        report = self.output.getvalue()
        self.assertLess(
            report.index("Lab.disk"), report.index("skip")
        )
        self.assertEqual(2, report.count("recheck"))

    def test_stop_and_end_of_input_never_authorise_skip(self):
        for answer in ("stop\n", "", "\n"):
            with self.subTest(answer=answer):
                decision = self.check_targets(Terminal(answer))
                self.assertTrue(decision.stopped)
                self.assertEqual((), decision.skipped)
                self.assertEqual((), decision.ready)

    def test_recheck_replaces_shortages_even_for_one_shot_plan(self):
        recovered = capacity.Capacity(101, 52, 1)

        decision = self.check_targets(
            Terminal("recheck\n"), self.budget, recovered,
        )
        self.assertEqual(recovered, decision.capacity)
        self.assertEqual(self.targets, decision.ready)
        self.assertFalse(decision.incomplete)
        self.assertEqual((), decision.diagnostics)

    def test_guest_disk_skip_keeps_diskless_case(self):
        guest = scenario("guest", 5, 8, 20)
        self.targets = (self.small, guest)
        budget = capacity.Capacity(100, 50, 1, guest_disk_mib=19)

        decision = self.check_targets(Terminal("skip\n"), budget)
        self.assertEqual((self.small,), decision.ready)
        skipped, = decision.skipped
        self.assertIs(guest, skipped.target)
        self.assertIn("NOT ENOUGH GUEST DISK SPACE", skipped.message)
        self.assertIn("required 20 MiB, available 19 MiB",
                      skipped.message)

    def test_retained_guest_space_blocks_only_excess_scratch(self):
        guest = scenario("guest", 5, 8, 20)
        scratch = scenario("scratch", 10, 28)
        self.targets = (guest, scratch)
        budget = shared_budget(28)

        decision = self.check_targets(StringIO("skip\n"), budget)
        self.assertTrue(decision.stopped)
        self.assertEqual((), decision.ready)
        self.assertIn("Lab.scratch", decision.diagnostics[0])
        self.assertNotIn("Lab.guest", self.output.getvalue())

        decision = self.check_targets(Terminal("skip\n"), budget)
        self.assertEqual((guest,), decision.ready)
        skipped, = decision.skipped
        self.assertIs(scratch, skipped.target)
        self.assertIn("required 48 MiB, available 28 MiB",
                      skipped.message)

    def test_retained_guest_peak_allows_stop_or_recheck(self):
        self.targets = (
            scenario("scratch", 10, 28),
            scenario("guest", 5, 8, 20),
        )
        tight = shared_budget(47)
        exact = shared_budget(48)

        decision = self.check_targets(Terminal("stop\n"), tight)
        self.assertTrue(decision.stopped)
        self.assertEqual((), decision.skipped)

        decision = self.check_targets(
            Terminal("recheck\n"), tight, exact
        )
        self.assertEqual(exact, decision.capacity)
        self.assertEqual(self.targets, decision.ready)
        self.assertFalse(decision.incomplete)

    def test_only_eligible_cases_in_this_file_retain_disks(self):
        guest = scenario("guest", 5, 8, 20)
        large = scenario("large", 101, 1, 25)
        oversized = scenario("oversized", 5, 0, 29)
        another = scenario("other", 5, 28)
        another.path = Path("tests/scenarios/test_other.py")
        self.targets = (large, guest, oversized, another)

        decision = self.check_targets(
            Terminal("skip\n"), shared_budget(28)
        )
        self.assertEqual((guest, another), decision.ready)
        memory, disk = decision.skipped
        self.assertIs(large, memory.target)
        self.assertIn("RAM", memory.message)
        self.assertNotIn("DISK", memory.message)
        self.assertIs(oversized, disk.target)
        self.assertIn("required 29 MiB, available 28 MiB",
                      disk.message)

    def test_diskless_and_separate_devices_keep_full_scratch(self):
        scratch = scenario("scratch", 10, 28)
        self.targets = (scenario("other", 5, 8), scratch)
        diskless = capacity.Capacity(100, 28, 1)

        decision = self.check_targets(StringIO(), diskless)
        self.assertEqual(self.targets, decision.ready)

        self.targets = (scenario("guest", 5, 8, 20), scratch)
        separate = capacity.Capacity(100, 28, 1, guest_disk_mib=20)
        decision = self.check_targets(StringIO(), separate)
        self.assertEqual(self.targets, decision.ready)

    def test_skip_all_is_incomplete(self):
        decision = self.check_targets(
            Terminal("skip\n"), capacity.Capacity(0, 0, 1),
        )
        self.assertEqual((), decision.ready)
        self.assertTrue(decision.incomplete)
        skipped = tuple(item.target for item in decision.skipped)
        self.assertEqual(self.targets, skipped)

    def test_report_shortage_blocks_skip_and_lists_workloads(self):
        decision = self.check_targets(
            Terminal("skip\nstop\n"), capacity.Capacity(100, 50, 0),
        )
        self.assertTrue(decision.stopped)
        self.assertEqual((), decision.skipped)
        report = "\n".join(decision.diagnostics)
        self.assertIn("RESULTS DISK SPACE", report)
        self.assertIn("required 1 MiB, available 0 MiB", report)
        self.assertIn("Lab.large", report)
        self.assertIn("Lab.disk", report)

    def test_unknown_capacity_never_means_unlimited(self):
        error = capacity.CapacityError("Cannot read memory.current")

        decision = self.check_targets(StringIO(), error)
        self.assertTrue(decision.stopped)
        self.assertIsNone(decision.capacity)
        self.assertIn("memory.current", self.output.getvalue())

        enough = capacity.Capacity(101, 52, 1)
        decision = self.check_targets(
            Terminal("recheck\n"), error, enough,
        )
        self.assertEqual(self.targets, decision.ready)
        self.assertFalse(decision.incomplete)


class AdmissionTests(unittest.TestCase):
    def test_retained_disks_overlap_later_scratch_until_exit(self):
        cases = [
            scenario("guest", 20, 8, 20),
            scenario("scratch", 10, 28),
        ]
        worker = capacity.peak(iter(cases))
        tight = shared_budget(47)
        exact = shared_budget(48)

        self.assertEqual("NO_FIT", capacity.admission(worker, tight))
        self.assertEqual("FIT", capacity.admission(worker, exact))
        self.assertEqual(cases[0].path, worker.path)
        self.assertEqual(20, worker.memory_mib)
        self.assertEqual(28, worker.storage_mib)
        self.assertEqual(20, worker.guest_disk_mib)
        self.assertEqual(48, worker.shared_storage_mib)

        separate = capacity.Capacity(100, 28, 1, guest_disk_mib=20)
        self.assertEqual("FIT", capacity.admission(worker, separate))

    def test_running_worker_keeps_both_reservations(self):
        worker = capacity.peak([
            scenario("guest", 20, 8, 20),
            scenario("scratch", 10, 28),
        ])
        budget = shared_budget(54)
        exact = scenario("exact", 5, 1, 5)
        extra = scenario("extra", 5, 1, 6)
        for target, expected in ((exact, "FIT"), (extra, "WAIT")):
            with self.subTest(case=target.case):
                result = capacity.admission(worker, budget, [target])
                self.assertEqual(expected, result)

                result = capacity.admission(target, budget, [worker])
                self.assertEqual(expected, result)

    def test_wait_if_sibling_reservations_change_devices(self):
        separate = capacity.Capacity(100, 30, 1, guest_disk_mib=30)
        shared = capacity.Capacity(
            100, 30, 1, guest_disk_mib=30, guest_shares_scratch=True
        )
        sibling = scenario("sibling", 10, 20)
        target = scenario("launch", 5, 0, 20)

        result = capacity.admission(
            target, separate, [sibling], current=shared
        )
        self.assertEqual("WAIT", result)

    def test_guest_reservations_and_live_ceiling(self):
        target = scenario("new", 5, 8, 20)
        busy = [scenario("first", 10, 0, 10)]
        idle = capacity.Capacity(100, 8, 1, guest_disk_mib=30)
        live = capacity.Capacity(90, 8, 1, guest_disk_mib=20)
        tight = capacity.Capacity(90, 8, 1, guest_disk_mib=19)

        result = capacity.admission(target, idle, busy, current=live)
        self.assertEqual("FIT", result)

        result = capacity.admission(target, idle, busy, current=tight)
        self.assertEqual("WAIT", result)
        result = capacity.admission(target, idle, current=tight)
        self.assertEqual("NO_FIT", result)

        busy.append(scenario("second", 5, 0, 1))
        result = capacity.admission(target, idle, busy, current=live)
        self.assertEqual("WAIT", result)
        result = capacity.admission(target, tight, busy)
        self.assertEqual("NO_FIT", result)

    def test_wait_only_for_releasable_capacity(self):
        budget = capacity.Capacity(100, 50, 1)
        active = [scenario("first", 30, 20), scenario("next", 10, 10)]
        needs_ram = scenario("ram", 61, 20)
        needs_disk = scenario("disk", 60, 21)
        too_big = scenario("large", 101, 1)

        for target in (needs_ram, needs_disk):
            with self.subTest(case=target.case):
                self.assertEqual(
                    "WAIT", capacity.admission(target, budget, active)
                )
                self.assertEqual(
                    "FIT", capacity.admission(target, budget)
                )

        self.assertEqual(
            "NO_FIT", capacity.admission(too_big, budget, active)
        )

    def test_live_free_is_a_ceiling_and_never_charged_twice(self):
        budget = capacity.Capacity(100, 50, 1)
        active = [scenario("first", 40, 30)]
        target = scenario("exact", 60, 20)
        live = capacity.Capacity(60, 20, 1)

        result = capacity.admission(
            target, budget, active, current=live,
        )
        self.assertEqual("FIT", result)

        for reduced in (
            capacity.Capacity(59, 20, 1),
            capacity.Capacity(60, 19, 1),
            capacity.Capacity(60, 20, 0),
        ):
            with self.subTest(reduced=reduced):
                result = capacity.admission(
                    target, budget, active, current=reduced,
                )
                self.assertEqual("WAIT", result)

                result = capacity.admission(
                    target, budget, current=reduced,
                )
                self.assertEqual("NO_FIT", result)


MIB = 1024 * 1024
SCRATCH = Path("/work/cache")
RESULTS = Path("/history/runs")
GUEST = Path("/lab/ssd")
MEMINFO = Path("/proc/meminfo")
MEMBERSHIP = Path("/proc/self/cgroup")
MOUNTS = Path("/proc/self/mountinfo")
ROOT = Path("/controllers")
PARENT = ROOT / "jobs"
LEAF = PARENT / "worker"


def filesystem(available_mib):
    return SimpleNamespace(
        f_flag=0,
        f_files=100,
        f_favail=20,
        f_frsize=4096,
        f_bavail=available_mib * 256,
        f_bfree=100000,
    )


class ProbeTests(unittest.TestCase):
    def setUp(self):
        check = patch.object(guest_storage, "check_mount")
        self.check_mount = check.start()
        self.addCleanup(check.stop)
        self.files = {
            MEMINFO: "MemFree: 0 kB\nMemAvailable: 1048576 kB\n",
            MEMBERSHIP: "0::/jobs/worker\n",
            MOUNTS: "1 0 0:1 / /controllers rw - cgroup2 none rw\n",
            LEAF / "memory.max": "max",
            LEAF / "memory.high": "max",
            PARENT / "memory.max": "max",
        }
        self.devices = {
            ROOT: 1,
            PARENT: 1,
            LEAF: 1,
            SCRATCH: 2,
            RESULTS.parent: 3,
            GUEST: 4,
        }
        self.disks = {
            SCRATCH: filesystem(81),
            RESULTS.parent: filesystem(4),
            GUEST: filesystem(20),
        }

    def read(self, path, **kwargs):
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    def stat(self, path, **kwargs):
        if path not in self.devices:
            raise FileNotFoundError(path)
        return SimpleNamespace(
            st_dev=self.devices[path],
            st_mode=0o40755,
        )

    def measure(self, **options):
        with patch.object(
            Path, "read_text", autospec=True, side_effect=self.read
        ), patch.object(
            Path, "stat", autospec=True, side_effect=self.stat
        ), patch(
            "os.statvfs", side_effect=self.disks.__getitem__
        ):
            return capacity.probe(SCRATCH, RESULTS, **options)

    def test_host_margin_and_user_disk_blocks(self):
        self.disks[SCRATCH].f_bavail += 255

        budget = self.measure()
        self.assertEqual(768, budget.memory_mib)
        self.assertEqual(80, budget.storage_mib)
        self.assertEqual(4, budget.results_mib)
        self.assertEqual(0, budget.guest_disk_mib)
        self.check_mount.assert_not_called()

    def test_guest_mount_required_on_every_disk_reading(self):
        budget = self.measure(guest_root=GUEST)
        self.check_mount.assert_called_once_with(GUEST)
        self.assertEqual(80, budget.storage_mib)
        self.assertEqual(4, budget.results_mib)
        self.assertEqual(20, budget.guest_disk_mib)
        self.assertFalse(budget.guest_shares_scratch)

        self.check_mount.side_effect = OSError("missing mount")
        del self.disks[GUEST]
        with self.assertRaisesRegex(
            capacity.CapacityError, "missing mount"
        ):
            self.measure(guest_root=GUEST)

    def test_vanished_guest_mount_never_uses_its_parent(self):
        del self.devices[GUEST]
        self.devices[GUEST.parent] = 5
        self.disks[GUEST.parent] = filesystem(100)

        with self.assertRaisesRegex(
            capacity.CapacityError, str(GUEST)
        ):
            self.measure(guest_root=GUEST)

    def test_unusable_guest_filesystem(self):
        guest = self.disks[GUEST]
        guest.f_frsize = 0
        with self.assertRaisesRegex(
            capacity.CapacityError, str(GUEST)
        ):
            self.measure(guest_root=GUEST)

        conditions = (("f_flag", os.ST_RDONLY), ("f_favail", 0))
        for field, value in conditions:
            with self.subTest(field=field):
                guest = filesystem(20)
                setattr(guest, field, value)
                self.disks[GUEST] = guest

                budget = self.measure(guest_root=GUEST)
                self.assertEqual(0, budget.guest_disk_mib)
                self.assertEqual(80, budget.storage_mib)

    def test_read_only_guest_bind_allows_diskless_sibling(self):
        self.devices[GUEST] = self.devices[SCRATCH]
        self.disks[GUEST] = filesystem(81)
        self.disks[GUEST].f_flag = os.ST_RDONLY
        guest = scenario("guest", 5, 8, 20)
        scratch = scenario("scratch", 10, 80)

        budget = self.measure(guest_root=GUEST)
        self.assertEqual(81, budget.staging_mib)
        self.assertEqual(4, budget.results_mib)
        self.assertEqual(80, budget.storage_mib)
        self.assertEqual(0, budget.guest_disk_mib)
        self.assertTrue(budget.guest_shares_scratch)

        idle = shared_budget(80)
        fit = capacity.admission(guest, idle, current=budget)
        self.assertEqual("NO_FIT", fit)

        decision = capacity.preflight(
            [guest, scratch], measure=lambda: budget,
            stdin=Terminal("skip\n"), stderr=Terminal(),
        )
        self.assertEqual((scratch,), decision.ready)
        skipped, = decision.skipped
        self.assertIs(guest, skipped.target)
        self.assertIn("GUEST DISK SPACE", skipped.message)
        self.assertIn("available 0 MiB", skipped.message)

        self.disks[GUEST].f_bavail = filesystem(80).f_bavail
        tight = self.measure(guest_root=GUEST)
        self.assertEqual(79, tight.storage_mib)
        self.assertEqual("NO_FIT", capacity.admission(scratch, tight))

    def test_guest_reading_can_reveal_too_few_report_inodes(self):
        self.devices[GUEST] = self.devices[RESULTS.parent]
        self.disks[GUEST].f_favail = 5

        budget = self.measure(guest_root=GUEST)
        issue, = budget.inode_shortages
        self.assertIn("History disk required 6 inodes", issue)
        self.assertIn("available 5", issue)

    def test_guest_and_history_share_only_the_results_reserve(self):
        self.devices[GUEST] = self.devices[RESULTS.parent]
        self.disks[RESULTS.parent] = filesystem(22)
        self.disks[GUEST] = filesystem(21)
        target = scenario("launch", 5, 80, 20)

        budget = self.measure(guest_root=GUEST)
        self.assertEqual(80, budget.storage_mib)
        self.assertEqual(21, budget.results_mib)
        self.assertEqual(20, budget.guest_disk_mib)
        self.assertFalse(budget.guest_shares_scratch)
        self.assertEqual("FIT", capacity.admission(target, budget))

        self.disks[RESULTS.parent] = filesystem(20)
        budget = self.measure(guest_root=GUEST)
        self.assertEqual(19, budget.guest_disk_mib)
        self.assertEqual("NO_FIT", capacity.admission(target, budget))

    def test_guest_and_scratch_share_only_the_staging_reserve(self):
        self.devices[GUEST] = self.devices[SCRATCH]
        self.disks[SCRATCH] = filesystem(29)
        self.disks[GUEST] = filesystem(30)
        target = scenario("launch", 5, 8, 20)

        budget = self.measure(guest_root=GUEST)
        self.assertTrue(budget.guest_shares_scratch)
        self.assertEqual(28, budget.storage_mib)
        self.assertEqual(28, budget.guest_disk_mib)
        self.assertEqual(4, budget.results_mib)
        self.assertEqual("FIT", capacity.admission(target, budget))

    def test_all_paths_share_space_for_work_and_both_reports(self):
        self.devices[GUEST] = self.devices[SCRATCH]
        self.devices[RESULTS.parent] = self.devices[SCRATCH]
        self.disks[RESULTS.parent] = filesystem(31)
        self.disks[GUEST] = filesystem(30)
        target = scenario("launch", 5, 8, 20)

        idle = self.measure(guest_root=GUEST)
        self.assertEqual(28, idle.storage_mib)
        self.assertEqual(28, idle.guest_disk_mib)
        self.assertEqual(29, idle.results_mib)
        self.assertEqual(30, idle.staging_mib)
        self.assertEqual("FIT", capacity.admission(target, idle))

        self.disks[GUEST] = filesystem(29)
        live = self.measure(guest_root=GUEST)
        result = capacity.admission(target, idle, current=live)
        self.assertEqual("NO_FIT", result)

        decision = capacity.preflight(
            [target], measure=lambda: live,
            stdin=StringIO(), stderr=StringIO(),
        )
        self.assertTrue(decision.stopped)
        message = decision.diagnostics[0]
        self.assertIn("Lab.launch", message)
        self.assertIn("SHARED SCRATCH AND GUEST DISK SPACE", message)
        self.assertIn("required 28 MiB, available 27 MiB", message)

    def test_shared_disk_reserves_both_copies_only_once(self):
        self.devices[RESULTS.parent] = self.devices[SCRATCH]
        self.disks[RESULTS.parent] = self.disks[SCRATCH]

        budget = self.measure()
        self.assertEqual(79, budget.storage_mib)
        self.assertEqual(80, budget.results_mib)

        self.disks[SCRATCH].f_bavail = 256
        budget = self.measure()
        self.assertEqual(0, budget.storage_mib)
        self.assertEqual(0, budget.results_mib)
        self.assertEqual(1, budget.staging_mib)

    def test_missing_staging_space_blocks_zero_storage_work(self):
        self.disks[SCRATCH].f_bavail = 0

        budget = self.measure()
        target = scenario("no_disk", 5, 0)
        self.assertEqual("NO_FIT", capacity.admission(target, budget))
        self.assertEqual(0, budget.staging_mib)
        self.assertEqual(4, budget.results_mib)

    def test_tightest_cgroup_across_all_levels(self):
        self.files.update({
            LEAF / "memory.max": str(900 * MIB),
            LEAF / "memory.high": str(800 * MIB),
            LEAF / "memory.current": str(100 * MIB),
            PARENT / "memory.max": str(2048 * MIB),
            PARENT / "memory.current": str(1800 * MIB + 1),
        })

        self.assertEqual(247, self.measure().memory_mib)

        self.files[PARENT / "memory.max"] = "max"
        self.assertEqual(700, self.measure().memory_mib)

        self.files[LEAF / "memory.current"] = str(901 * MIB)
        self.assertEqual(0, self.measure().memory_mib)

    def test_v1_memory_takes_priority_on_hybrid_host(self):
        hybrid = "0::/other\n3:cpu,memory:/jobs/worker"
        self.files[MEMBERSHIP] = hybrid
        self.files[MOUNTS] = (
            "1 0 0:1 / /unified rw - cgroup2 none rw\n"
            "2 0 0:2 / /controllers rw - cgroup none rw,cpu,memory\n"
        )
        for group in (ROOT, PARENT, LEAF):
            limit = group / "memory.limit_in_bytes"
            usage = group / "memory.usage_in_bytes"
            self.files[limit] = str(800 * MIB)
            self.files[usage] = str(10 * MIB)
        self.files[PARENT / "memory.usage_in_bytes"] = str(701 * MIB)

        self.assertEqual(99, self.measure().memory_mib)

    def test_mount_root_is_relative_to_the_cgroup_hierarchy(self):
        self.files[MEMBERSHIP] = "0::/tenant/jobs/worker"
        self.files[MOUNTS] = (
            "1 0 0:1 /tenant /controllers rw - cgroup2 none rw\n"
        )
        self.files[ROOT / "memory.max"] = str(300 * MIB)
        self.files[ROOT / "memory.current"] = str(150 * MIB)

        self.assertEqual(150, self.measure().memory_mib)

    def test_unavailable_or_malformed_reading_names_the_source(self):
        for path, content, expected in (
            (MEMINFO, "MemAvailable: 123 MB", "MemAvailable"),
            (MEMBERSHIP, "", "cgroup"),
            (MEMBERSHIP, "0::/../other", "cgroup"),
            (MOUNTS, "", "mountinfo"),
            (LEAF / "memory.max", "-1", "memory.max"),
            (LEAF / "memory.max", "1024", "memory.current"),
        ):
            with self.subTest(path=path, content=content):
                with patch.dict(self.files, {path: content}):
                    with self.assertRaisesRegex(
                        capacity.CapacityError, expected
                    ):
                        self.measure()

    def test_unknown_filesystem_capacity_includes_directory(self):
        self.disks[RESULTS.parent].f_frsize = 0

        with self.assertRaisesRegex(
            capacity.CapacityError, "/history"
        ):
            self.measure()

    def test_shared_disk_can_shrink_between_measurements(self):
        self.devices[RESULTS.parent] = self.devices[SCRATCH]

        budget = self.measure()
        self.assertEqual(2, budget.storage_mib)
        self.assertEqual(3, budget.results_mib)

    def test_v1_memory_and_swap_limit_can_be_tighter_than_ram(self):
        self.files[MEMBERSHIP] = "2:memory:/"
        self.files[MOUNTS] = (
            "2 0 0:2 / /controllers rw - cgroup none rw,memory\n"
        )
        self.files.update({
            ROOT / "memory.limit_in_bytes": str(512 * MIB),
            ROOT / "memory.usage_in_bytes": str(100 * MIB),
            ROOT / "memory.memsw.limit_in_bytes": str(600 * MIB),
            ROOT / "memory.memsw.usage_in_bytes": str(590 * MIB),
        })

        self.assertEqual(10, self.measure().memory_mib)

    def test_no_delegation_still_checks_parent_and_host(self):
        del self.files[LEAF / "memory.max"]
        del self.files[LEAF / "memory.high"]
        self.files[PARENT / "memory.max"] = str(800 * MIB)
        self.files[PARENT / "memory.current"] = str(100 * MIB)

        self.assertEqual(700, self.measure().memory_mib)

        self.files[MEMINFO] = "MemAvailable: 100 kB"
        self.assertEqual(0, self.measure().memory_mib)

    def test_report_needs_writable_disk_and_free_inodes(self):
        self.disks[SCRATCH].f_favail = 0
        self.disks[RESULTS.parent].f_flag = os.ST_RDONLY

        budget = self.measure()
        self.assertEqual(0, budget.results_mib)
        self.assertEqual(0, budget.staging_mib)

    def test_split_disks_need_overview_and_history_inodes(self):
        target = scenario("small", 1, 0)
        scratch = self.disks[SCRATCH]
        history = self.disks[RESULTS.parent]
        # The history directory itself is missing.
        for free_scratch, free_history, expected in (
            (1, 6, "NO_FIT"),
            (2, 1, "NO_FIT"),
            (2, 5, "NO_FIT"),
            (2, 6, "FIT"),
        ):
            with self.subTest(
                cache=free_scratch, history=free_history
            ):
                scratch.f_favail = free_scratch
                history.f_favail = free_history
                result = capacity.admission(target, self.measure())
                self.assertEqual(expected, result)

        self.devices[RESULTS] = self.devices[RESULTS.parent]
        self.disks[RESULTS] = history
        history.f_favail = 5
        result = capacity.admission(target, self.measure())
        self.assertEqual("FIT", result)

        history.f_favail = 4
        result = capacity.admission(target, self.measure())
        self.assertEqual("NO_FIT", result)

    def test_shared_disk_counts_reports_and_missing_parents(self):
        self.devices[RESULTS.parent] = self.devices[SCRATCH]
        target = scenario("small", 1, 0)
        # One missing history directory, five history inodes and
        # two for the cached overview. Use the tighter reading.
        self.disks[SCRATCH].f_favail = 8
        self.disks[RESULTS.parent].f_favail = 7

        output = StringIO()
        decision = capacity.preflight(
            [target], measure=self.measure,
            stdin=StringIO(), stderr=output,
        )
        self.assertTrue(decision.stopped)
        message = "required 8 inodes, available 7"
        self.assertIn(message, output.getvalue())

        self.disks[RESULTS.parent].f_favail = 8
        result = capacity.admission(target, self.measure())
        self.assertEqual("FIT", result)

    def test_unreported_inode_counts_do_not_mean_full(self):
        for disk in self.disks.values():
            disk.f_files = 0
            disk.f_favail = 0

        target = scenario("small", 1, 0)
        result = capacity.admission(target, self.measure())
        self.assertEqual("FIT", result)

    def test_masked_cgroup_must_not_fall_back_to_host_ram(self):
        original = self.files[MOUNTS]
        alternate = (
            "3 0 0:1 /jobs/worker /worker rw - cgroup2 none rw\n"
        )
        visible = Path("/worker")
        self.devices[visible] = 1
        self.files[visible / "memory.max"] = str(16 * MIB)
        self.files[visible / "memory.current"] = "0"

        for mask in (LEAF, PARENT, ROOT):
            with self.subTest(mask=mask), patch.dict(self.files):
                overlay = f"2 1 0:2 / {mask} rw - tmpfs none rw\n"
                self.files[MOUNTS] = original + overlay + alternate
                for group in (ROOT, PARENT, LEAF):
                    hidden = group.is_relative_to(mask)
                    self.devices[group] = 2 if hidden else 1
                    if hidden:
                        self.files.pop(group / "memory.max", None)
                        self.files.pop(group / "memory.high", None)

                with self.assertRaisesRegex(
                    capacity.CapacityError, "masked"
                ):
                    self.measure()
