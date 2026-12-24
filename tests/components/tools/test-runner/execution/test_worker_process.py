import os
import signal
import subprocess
import sys
from select import select
from unittest.mock import patch

from discovery.paths import REPOSITORY
from execution import scheduler
from execution.progress import Progress
from reporting.live_display import LiveDisplay
from results.result_tree import ResultItem

from .scenario_project import AVAILABLE, ScenarioProject


class WorkerProcessTests(ScenarioProject):
    def test_terminal_replays_only_completed_states(self):
        """Preserve step timings and colours without stale markers."""
        target = self.scenario("terminal", "pass")
        cases = {target.case: target}
        worker = scheduler.Worker(
            target.path, cases, cases, self.root
        )
        item = ResultItem("Finished", "PASS")
        steps = [("Wait for a response", "PASS", "", 2.25)]
        worker.finished[target.case] = ("Finished", 3.5, steps, item)
        self.display.isatty = lambda: True
        with patch.dict(os.environ, TERM="xterm", COLUMNS="60"):
            os.environ.pop("NO_COLOR", None)
            view = LiveDisplay("Scenarios", self.display)

        worker.report(Progress(1, view))

        text = self.display.getvalue()
        self.assertNotIn("RUNNING", text)
        self.assertNotIn("\r", text)
        self.assertEqual(1, text.count("Wait for a response"))
        self.assertIn("2.25s", text)
        self.assertIn("\033[32m[OK]\033[0m", text)
        self.assertIn("\033[32mPASSED\033[0m  3.50s", text)

    def test_lost_worker_blocks_new_dispatch(self):
        lost = self.scenario("lost", "os._exit(0)", memory=100)
        later = self.scenario("later", "Path('later').touch()")

        results = self.execute(lost, later)
        self.assertEqual("ERROR", results[lost.path].summary())
        self.assertEqual("ERROR", results[later.path].summary())
        self.assertEqual({lost}, self.lease.pending)
        self.assertFalse((self.root / "later").exists())

    def test_rejects_mismatched_result_and_keeps_reservation(self):
        target = self.scenario("wrong", """\
self._reporter.send("result", "Other.test_action")
""")
        results = self.execute(target)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertIn("Other.test_action", self.display.getvalue())
        self.assertEqual({target}, self.lease.pending)

    def test_interruption_denies_grant_and_reaps_worker(self):
        target = self.scenario("interrupt", """\
Path("worker").write_text(str(os.getpid()))
self.before_boot()
Path("launched").touch()
""")

        def interrupt():
            if (self.root / "worker").exists():
                raise KeyboardInterrupt
            return AVAILABLE

        with self.assertRaises(KeyboardInterrupt) as caught:
            self.execute(target, measure=interrupt)
        partial = caught.exception.results
        self.assertEqual("ERROR", partial[target.path].summary())
        self.assertFalse((self.root / "launched").exists())
        pid = int((self.root / "worker").read_text())
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_start_failure_leaves_no_false_cleanup_marker(self):
        target = self.scenario("unavailable", "pass")
        with patch("subprocess.Popen", side_effect=OSError("absent")):
            results = self.execute(target)

        self.assertEqual("ERROR", results[target.path].summary())
        self.assertIn("absent", self.display.getvalue())
        self.assertFalse(self.lease.pending)

    def test_stalled_worker_is_reaped_without_clearing_evidence(self):
        stalled = self.scenario("stalled", """\
import signal
signal.signal(signal.SIGINT, signal.SIG_IGN)
self.before_boot()
Path("worker").write_text(str(os.getpid()))
time.sleep(60)
""")
        timeout = patch("execution.worker_process.SILENCE_SECONDS", 2)
        with timeout, patch.object(scheduler, "DRAIN_SECONDS", 0.1):
            results = self.execute(stalled)

        self.assertEqual("ERROR", results[stalled.path].summary())
        self.assertEqual({stalled}, self.lease.pending)
        pid = int((self.root / "worker").read_text())
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_ctrl_c_during_start_still_reaps_the_worker(self):
        target = self.scenario("startup", "pass")
        started = []
        start = scheduler.Worker.start
        handler = signal.default_int_handler
        previous = signal.signal(signal.SIGINT, handler)
        self.addCleanup(signal.signal, signal.SIGINT, previous)

        def interrupt(worker, repository):
            start(worker, repository)
            started.append(worker)
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)

        with patch.object(scheduler.Worker, "start", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.execute(target)

        worker, = started
        try:
            self.assertIsNotNone(worker.process.returncode)
            self.assertIs(handler, signal.getsignal(signal.SIGINT))
        finally:
            worker.events.close()
            worker.process.stdin.close()
            worker.process.wait(timeout=5)

    def test_descendant_blocks_reuse_of_worker_budget(self):
        self.run_survivor("group")

    def test_detached_grandchild_blocks_reuse_of_worker_budget(self):
        self.run_survivor("detached")

    def test_detached_child_at_exit_blocks_budget_reuse(self):
        self.run_survivor("shutdown")

    def run_survivor(self, mode):
        # A disposable harness adopts only its own synthetic orphan.
        # Never change the self-test runner's child handling.
        harness = """
import ctypes
import sys
from importlib import import_module

PR_SET_CHILD_SUBREAPER = 36
if ctypes.CDLL(None).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
    raise RuntimeError("Cannot adopt the synthetic child")
sys.path[:0] = ["tools/test-runner", "."]
test = import_module(sys.argv[1]).WorkerProcessTests()
try:
    test.setUp()
    test.check_survivor(sys.argv[2])
finally:
    test.doCleanups()
"""
        run = subprocess.run(
            [sys.executable, "-IB", "-c", harness, __name__, mode],
            cwd=REPOSITORY,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(0, run.returncode, run.stderr)

    def check_survivor(self, mode):
        source = """\
import atexit
import subprocess
from textwrap import dedent
child = dedent('''
from pathlib import Path
import time
deadline = time.monotonic() + 8
while not Path("release").exists() and time.monotonic() < deadline:
    time.sleep(0.01)
Path("child-finished").touch()
''')
"""
        if mode in ("group", "shutdown"):
            # Exercise the parent check after the last worker event.
            source += f"""
def on_exit():
    detached = {mode == "shutdown"}
    proc = subprocess.Popen(
        [sys.executable, "-IB", "-c", child],
        start_new_session=detached,
    )
    Path("pid").write_text(str(proc.pid))
    if not detached:
        # Force the parent to check the group without worker help.
        os._exit(0)
atexit.register(on_exit)
"""
        else:
            source += """
parent = dedent('''
import subprocess
import sys
from pathlib import Path
proc = subprocess.Popen(
    [sys.executable, "-IB", "-c", sys.argv[1]],
    start_new_session=True,
)
Path("pid").write_text(str(proc.pid))
''')
subprocess.run([sys.executable, "-IB", "-c", parent, child],
               check=True)
"""
        target = self.scenario("survivor", source, memory=100)
        later = self.scenario(
            "later", "Path('later').touch()", memory=100
        )

        try:
            results = self.execute(target, later)
        finally:
            (self.root / "release").touch()
            pid = int((self.root / "pid").read_text())
            self.assertEqual((pid, 0), os.waitpid(pid, 0))
            self.assertTrue((self.root / "child-finished").exists())

        self.assertEqual("ERROR", results[target.path].summary())
        reason = {
            "group": "process group",
            "detached": "descendant",
            "shutdown": "Worker exited with status 1",
        }[mode]
        self.assertIn(reason, self.display.getvalue())
        if mode == "shutdown":
            self.assertIn(
                "descendant at exit", self.stderr.getvalue()
            )
        self.assertEqual({target}, self.lease.pending)
        self.assertFalse((self.root / "later").exists())

    def test_unreaped_child_keeps_reservation(self):
        target = self.scenario("unreaped", """\
pid = os.fork()
if not pid:
    os._exit(0)
os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
""")
        results = self.execute(target)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertIn("descendant", self.display.getvalue())
        self.assertEqual({target}, self.lease.pending)

    def test_failure_in_step_cannot_accompany_passing_receipt(self):
        target = self.scenario("inconsistent", """\
self._reporter.progress.steps.append(("check", "FAIL", "bad", 0.1))
""")
        results = self.execute(target)
        self.assertEqual("ERROR", results[target.path].summary())
        self.assertEqual(0, self.progress.summary.passed)
        self.assertEqual({target}, self.lease.pending)

    def test_owner_loss_during_setup_or_launch_unwinds_fixtures(self):
        target = self.scenario("loss", "pass")
        self.write(target.path, """\
unittest.addModuleCleanup(Path("cleaned").touch)

def tearDownModule():
    Path("torn-down").touch()

class Check(Scenario):
    def test_action(self):
        self.before_boot()
        Path("granted").touch()
        self.disposed()
""")
        for stage in ("case", "launch", "active"):
            with self.subTest(stage=stage):
                self.disconnect(target, stage)
                granted = self.root / "granted"
                self.assertEqual(stage == "active", granted.exists())
                for marker in ("torn-down", "cleaned"):
                    path = self.root / marker
                    self.assertTrue(path.exists(), marker)
                    path.unlink()

    def disconnect(self, target, stage):
        cases = {target.case: target}
        worker = scheduler.Worker(
            target.path, cases, cases, self.root / stage
        )
        worker.start(self.root)
        process = worker.process
        try:
            self.receive(worker)
            worker.approve_module()
            self.receive(worker)
            self.assertEqual(target.case, worker.checking)
            if stage != "case":
                worker.approve_case()
                self.receive(worker)
                self.assertEqual("requested", worker.launch)
            worker.events.close()
            if stage == "active":
                worker.grant()
            process.stdin.close()
            process.wait(timeout=5)
        finally:
            worker.events.close()
            process.stdin.close()
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    def receive(self, worker):
        ready, _, _ = select([worker.events], [], [], 5)
        self.assertTrue(ready)
        self.assertTrue(worker.read())
