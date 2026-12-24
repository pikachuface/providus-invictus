import fcntl
import os
import subprocess
import sys
import unittest
from pathlib import Path
from select import select
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from execution import locks


TIMEOUT_SECONDS = 10
RUNNER = Path(locks.__file__).resolve().parents[1]
FIRST = "tests/components/tools/a/test_example.py"
LAST = "tests/components/tools/z/test_example.py"
LAB = "tests/scenarios/tools/lab/test_example.py"


def target(path, case=None):
    return SimpleNamespace(path=Path(path), case=case)


# A second terminal must observe the same locks from another checkout.
OTHER_RUNNER = """\
import sys
from pathlib import Path
from types import SimpleNamespace
from select import select

sys.path.insert(0, sys.argv[1])
from execution.locks import hold

case = sys.argv[3] or None
target = SimpleNamespace(path=Path(sys.argv[2]), case=case)
with hold([target], "other-run") as lease:
    if target.case:
        lease.reserve(target)
    print("ready", flush=True)
    select([sys.stdin], [], [], int(sys.argv[4]))
"""


class LockTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        environment = patch.dict(os.environ, HOME=temporary.name)
        environment.start()
        self.addCleanup(environment.stop)

    def start_owner(self, item):
        checkout = self.home / "other checkout"
        checkout.mkdir()
        process = subprocess.Popen(
            [
                sys.executable,
                "-ISB",
                "-c",
                OTHER_RUNNER,
                str(RUNNER),
                str(item.path),
                item.case or "",
                str(TIMEOUT_SECONDS),
            ],
            cwd=checkout,
            env={"HOME": str(self.home)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop_owner, process)
        pipes = [process.stdout]
        readable, _, _ = select(pipes, [], [], TIMEOUT_SECONDS)
        self.assertTrue(readable, "Other runner did not start")
        ready = process.stdout.readline()
        if ready != "ready\n":
            self.fail(process.communicate(timeout=TIMEOUT_SECONDS))
        return process

    def stop_owner(self, process):
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=TIMEOUT_SECONDS)

    def test_conflict_releases_the_rest_of_the_selection(self):
        """Other checkout - Report the owner and start no tests"""
        first = target(FIRST)
        last = target(LAST)
        process = self.start_owner(last)

        with self.assertRaises(locks.LockError) as conflict:
            with locks.hold([last, first], "contender"):
                self.fail("Started a partially locked run")
        message = str(conflict.exception)
        self.assertIn(LAST, message)
        self.assertIn("other-run", message)
        self.assertIn(str(process.pid), message)

        # Sorting must have taken the first lock before the conflict.
        records = [p.read_text() for p in self.home.rglob("*.lock")]
        self.assertTrue(any(FIRST in record for record in records))

        with locks.hold([first, first], "independent"):
            pass

        process.kill()
        process.wait(timeout=TIMEOUT_SECONDS)
        with locks.hold([last], "retry"):
            pass

    def test_redirected_parent_cannot_combine_state_and_cache(self):
        """Redirected roots - Refuse before creating either root"""
        for name in (".local", ".local/state", ".cache"):
            with self.subTest(name=name), TemporaryDirectory() as tmp:
                home = Path(tmp)
                redirect = home / name
                redirect.parent.mkdir(parents=True, exist_ok=True)
                destination = home / ".cache"
                if name == ".cache":
                    destination = home / ".local"
                destination.mkdir()
                redirect.symlink_to(destination)

                with patch.dict(os.environ, HOME=tmp):
                    with self.assertRaises(locks.LockError):
                        with locks.hold([target(FIRST)], "unsafe"):
                            self.fail("Accepted a redirected path")
                self.assertFalse(list(home.rglob("magnum-opus")))

    def test_last_owner_is_only_advisory(self):
        """Rewrite window - The last record may be stale"""
        item = target(FIRST)
        with locks.hold([item], "previous"):
            pass
        path, = self.home.rglob("*.lock")

        # The next owner holds the inode but has not written yet.
        with path.open("rb") as current:
            fcntl.flock(current, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(locks.LockError) as conflict:
                with locks.hold([item], "contender"):
                    self.fail("Ignored an existing lock")

        message = str(conflict.exception)
        self.assertIn(FIRST, message)
        self.assertIn("previous", message)
        self.assertIn("may be stale", message)

    def test_lock_file_retains_its_inode_across_runs(self):
        """Stable lock - A competing descriptor sees the owner"""
        item = target(FIRST)
        with locks.hold([item], "original"):
            path, = self.home.rglob("*.lock")
            original = path.stat()
            with path.open("rb") as reader:
                with self.assertRaises(BlockingIOError):
                    flags = fcntl.LOCK_EX | fcntl.LOCK_NB
                    fcntl.flock(reader, flags)

        with locks.hold([item], "next"):
            self.assertTrue(os.path.samestat(original, path.stat()))
            self.assertIn("next", path.read_text())

    def test_cache_replacement_cannot_steal_a_lock(self):
        """Cache eviction - Keep ownership until the runner exits"""
        item = target(FIRST)
        cache = self.home / ".cache"

        with locks.hold([item], "original"):
            path, = cache.rglob("*.lock")
            self.assertIn("test_example.py", path.name)
            path.unlink()
            path.touch(mode=0o600)

            with self.assertRaisesRegex(locks.LockError, "original"):
                with locks.hold([item], "second"):
                    self.fail("Stole the original lock")

        with locks.hold([item], "retry"):
            pass

    def test_linked_lock_never_changes_another_file(self):
        """Unexpected link - Refuse acquisition without truncation"""
        item = target(FIRST)
        with locks.hold([item], "first"):
            pass
        path, = self.home.rglob("*.lock")
        other = self.home / "unrelated"
        other.write_text("unchanged")
        other.chmod(0o600)

        for link in (os.link, os.symlink):
            with self.subTest(link=link.__name__):
                path.unlink()
                link(other, path)

                with self.assertRaises((locks.LockError, OSError)):
                    with locks.hold([item], "second"):
                        self.fail("Accepted linked lock")
                self.assertEqual("unchanged", other.read_text())

    def test_schedulers_exclude_even_disjoint_scenarios(self):
        """One scheduler - Components may still run independently"""
        first = target(LAB, "Lab.test_a")
        second = target(LAB, "Lab.test_b")

        with locks.hold([first], "original"):
            with self.assertRaises(locks.LockError) as conflict:
                with locks.hold([second], "second"):
                    self.fail("Started an independent scheduler")
            message = str(conflict.exception)
            self.assertIn("scheduler", message)
            self.assertIn("original", message)
            self.assertIn(first.case, message)

            with locks.hold([target(FIRST)], "component"):
                pass

    def test_only_confirmed_reservations_are_retired(self):
        """Two scenarios - Keep the lost worker's own marker"""
        first = target(LAB, "Lab.test_a")
        second = target(LAB, "Lab.test_b")

        with self.assertRaisesRegex(locks.LockError, "test_b"):
            with locks.hold([first, second], "run") as lease:
                lease.reserve(first)
                lease.reserve(second)
                lease.confirm_cleanup(first)
                with self.assertRaises(locks.LockError):
                    lease.confirm_cleanup(first)

        marker, = self.home.rglob("*.pending")
        self.assertIn(second.case, marker.read_text())
        self.assertEqual(0o600, marker.stat().st_mode & 0o777)
        self.assertEqual(0o700, marker.parent.stat().st_mode & 0o777)

        with self.assertRaises(locks.LockError):
            lease.confirm_cleanup(second)
        self.assertTrue(marker.exists())

    def test_killed_runner_leaves_dispatch_blocked(self):
        """Runner death - Keep blocking after the flock disappears"""
        first = target(LAB, "Lab.test_interrupted")
        second = target(LAB, "Lab.test_next")
        process = self.start_owner(first)

        process.kill()
        process.wait(timeout=TIMEOUT_SECONDS)
        cache = self.home / ".cache"
        cache.rename(self.home / "discarded")
        cache.mkdir()

        with self.assertRaises(locks.LockError) as conflict:
            with locks.hold([second], "second"):
                self.fail("Launched before disposal was confirmed")
        message = str(conflict.exception)
        self.assertIn(first.case, message)
        self.assertIn("other-run", message)
        marker, = self.home.rglob("*.pending")
        self.assertIn(str(marker), message)

        with locks.hold([target(FIRST)], "component"):
            pass
        self.assertTrue(marker.exists())

    def test_relay_exit_cannot_confirm_cleanup(self):
        """Relay death - Wait for separate supervisor evidence"""
        item = target(LAB, "Lab.test_relay")

        with locks.hold([item], "original") as lease:
            lease.reserve(item)
            relay = subprocess.Popen(
                [sys.executable, "-ISB", "-c", "input()"],
                stdin=subprocess.PIPE,
            )
            self.addCleanup(self.stop_owner, relay)
            relay.kill()
            relay.wait(timeout=TIMEOUT_SECONDS)

            marker, = self.home.rglob("*.pending")
            with self.assertRaises(locks.LockError):
                lease.reserve(item)
            self.assertTrue(marker.exists())

            lease.confirm_cleanup(item)
            self.assertFalse(marker.exists())

        with locks.hold([item], "next"):
            pass

    def test_interruption_preserves_evidence_and_exception(self):
        """Uncertain cleanup - Propagate the original exception"""
        item = target(LAB, "Lab.test_cancel")

        with self.assertRaises(KeyboardInterrupt):
            with locks.hold([item], "interrupted") as lease:
                lease.reserve(item)
                raise KeyboardInterrupt

        with self.assertRaisesRegex(locks.LockError, "interrupted"):
            with locks.hold([item], "next"):
                self.fail("Reclaimed an unresolved reservation")

    def test_child_cannot_release_or_extend_parent_ownership(self):
        """Fork - Only the parent can own locks and cleanup"""
        item = target(LAB, "Lab.test_fork")
        reader, writer = os.pipe()
        with locks.hold([item], "parent") as lease:
            pid = os.fork()
            if pid == 0:
                try:
                    os.close(writer)
                    # Wait until only inherited locks could remain.
                    os.read(reader, 1)
                    with self.assertRaises(locks.LockError):
                        lease.reserve(item)
                    with locks.hold([item], "child"):
                        os._exit(0)
                finally:
                    os._exit(1)
            os.close(reader)

        os.close(writer)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(0, os.waitstatus_to_exitcode(status))

    def test_exec_child_cannot_extend_parent_ownership(self):
        """Exec - Release locks while a child is still alive"""
        item = target(FIRST)

        with locks.hold([item], "parent"):
            child = subprocess.Popen(
                [sys.executable, "-ISB", "-c", "input()"],
                stdin=subprocess.PIPE,
                close_fds=False,
            )
            self.addCleanup(self.stop_owner, child)

        with locks.hold([item], "next"):
            self.assertIsNone(child.poll())

    def test_incomplete_marker_still_blocks_launch(self):
        """Interrupted marker write - Never infer disposal"""
        item = target(LAB, "Lab.test_partial")
        with self.assertRaises(KeyboardInterrupt):
            with locks.hold([item], "parent") as lease:
                lease.reserve(item)
                raise KeyboardInterrupt
        marker, = self.home.rglob("*.pending")
        marker.write_bytes(b"")

        with self.assertRaises(locks.LockError):
            with locks.hold([item], "retry"):
                self.fail("Ignored an incomplete reservation")
        self.assertTrue(marker.exists())

    def test_replaced_marker_requires_investigation(self):
        """Changed evidence - Do not discard another reservation"""
        item = target(LAB, "Lab.test_marker")

        with self.assertRaises(locks.LockError):
            with locks.hold([item], "original") as lease:
                lease.reserve(item)
                marker, = self.home.rglob("*.pending")
                marker.write_text("unrelated reservation")

                lease.confirm_cleanup(item)
        self.assertEqual("unrelated reservation", marker.read_text())

    def test_ambiguous_names_still_get_distinct_locks(self):
        """Long paths - Keep differences past the visible prefix"""
        # Both filenames fall beyond the readable lock prefix.
        directory = "tests/components/" + "a" * 160
        first = target(f"{directory}/first.py")
        second = target(f"{directory}/second.py")

        with locks.hold([second, first], "owner"):
            files = list(self.home.rglob("*.lock"))
            self.assertEqual(2, len(files))
            for path in files:
                self.assertTrue(path.name.startswith("magnum-opus-"))
