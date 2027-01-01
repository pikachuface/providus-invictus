import os
import shutil
import signal
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SESSION_CALLS = ["config", "up", "wait", "down", "upload shop"]

STAND_IN = r"""#!/usr/bin/env python3
import os
import signal
import subprocess
import sys
from pathlib import Path

# Docker gets "compose OPERATION ...". Backup gets "upload NAME".
docker = Path(sys.argv[0]).name == "docker"
operation = sys.argv[2] if docker else sys.argv[1]
home = Path.home()
process_group = home / "process-group"
scenario = os.environ["SCENARIO"]

if operation in ("down", "upload"):
    # Like Compose, listen again even if the launcher now ignores signals.
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    os.killpg(int(process_group.read_text()), signal.SIGTERM)

with (home / "events").open("a") as events:
    print(operation if docker else " ".join(sys.argv[1:]), file=events)

if operation == "config":
    assert os.environ["COMPOSE_PROJECT_NAME"] == "shop"
    assert Path(os.environ["COMPOSE_FILE"]).is_file()
    print("web", "worker", sep="\n")
elif operation == "up":
    process_group.write_text(str(os.getpgrp()))
    assert "--wait" in sys.argv and "--detach" in sys.argv
    data = Path(os.environ["SERVICE_DATA"])
    assert data == Path.cwd() / ".local/state/shop"
    assert (data / "web").is_dir() and (data / "worker").is_dir()
    if scenario == "interrupt":
        os.killpg(os.getpgrp(), signal.SIGTERM)
elif operation == "wait" and scenario != "stopped":
    assert not Path("/proc/self/fd/9").exists()
    # Signal the launcher alone. The repeat signal during down releases this waiter.
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    os.kill(int(process_group.read_text()), signal.SIGINT)
    if signal.sigtimedwait({signal.SIGTERM}, 5) is None:
        with (home / "events").open("a") as events:
            print("timeout", file=events)
elif operation == "upload" and "OTHER_CHECKOUT" in os.environ:
    other = os.environ.pop("OTHER_CHECKOUT")
    result = subprocess.run(["./bin/service", "shop"], cwd=other, start_new_session=True, timeout=5)
    assert result.returncode > 0

sys.exit(scenario == "fail-" + operation)
"""


class ServiceTests(unittest.TestCase):
    def invoke(self, expected_calls, *, name="shop", scenario="", expect_success=False):
        home = Path(self.enterContext(TemporaryDirectory()))
        root = home / "test checkout"
        folder = root / "infrastructure/personal-workstation/services/shop"
        folder.mkdir(parents=True)
        (folder / "compose.yaml").write_text("x-ready-message: Open the shop\n")
        data = root / ".local/state/shop"
        if scenario != "missing-data":
            data.mkdir(parents=True)
        if scenario == "linked-folder":
            target = home / "other disk"
            target.mkdir()
            (data / "worker").symlink_to(target)

        commands = root / "bin"
        commands.mkdir()
        shutil.copy("bin/service", commands)
        for program in ("docker", "backup"):
            command = commands / program
            command.write_text(STAND_IN)
            command.chmod(0o700)

        env = dict(
            HOME=home, XDG_RUNTIME_DIR=home, PATH=f"{commands}:{os.defpath}",
            SCENARIO=scenario, COMPOSE_PROJECT_NAME="other", COMPOSE_FILE="wrong.yaml",
        )
        if scenario == "second-session":
            env["OTHER_CHECKOUT"] = shutil.copytree(root, home / "second")

        events = home / "events"
        events.touch()
        result = subprocess.run(
            ["./service", name], cwd=commands, start_new_session=True, env=env,
            # A background run ignores SIGINT, and sh cannot trap a signal it inherited as ignored.
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(events.read_text().splitlines(), expected_calls, result.stderr)
        if expect_success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertGreater(result.returncode, 0, result.stderr)
        return result.stdout + result.stderr

    def test_signal(self):
        """Repeated signals - Finish shutdown and upload in order"""
        output = self.invoke(SESSION_CALLS, expect_success=True)
        self.assertIn("Open the shop", output)

    def test_second_session(self):
        """Concurrent checkout - Refuse a second session during upload before Docker runs"""
        self.invoke(SESSION_CALLS, scenario="second-session", expect_success=True)

    def test_unexpected_stop(self):
        """Containers exit - Save the data and report failure"""
        output = self.invoke(SESSION_CALLS, scenario="stopped")
        self.assertIn("stopped unexpectedly", output)

    def test_failed_start(self):
        """Failed start - Show logs and remove containers without replacing the backup"""
        output = self.invoke(["config", "up", "logs", "down"], scenario="fail-up")
        self.assertNotIn("Open the shop", output)

        self.invoke(["config", "up", "down"], scenario="interrupt")

    def test_cleanup_failures(self):
        """Cleanup - Skip upload after failed shutdown and explain how to retry each failure"""
        output = self.invoke(["config", "up", "wait", "down"], scenario="fail-down")
        self.assertIn("./bin/service shop", output)

        output = self.invoke(SESSION_CALLS, scenario="fail-upload")
        self.assertIn("./bin/backup upload shop", output)

    def test_refusals(self):
        """Missing data or unknown service - Show recovery steps before calling Docker"""
        output = self.invoke([], scenario="missing-data")
        self.assertIn("./bin/backup download shop", output)
        self.assertIn("mkdir -p .local/state/shop", output)

        for name in ("missing", "./shop"):
            self.assertIn("shop", self.invoke([], name=name))

    def test_linked_folder(self):
        """Linked data folder - Refuse to start when backup would save only the link"""
        output = self.invoke(["config"], scenario="linked-folder")
        self.assertIn(".local/state/shop/worker", output)
