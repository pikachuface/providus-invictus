import os
import shutil
import subprocess

from .fixtures.terminal import read_until, terminal
from .fixtures.trial import Trial, observes


class CommandTests(Trial):
    @observes({"terminal": True, "uv": True, "sops": True, "key": True})
    def test_missing_terminal_tool_or_key_is_named(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})

        def error(*args, path):
            result = subprocess.run([self.launcher, *args], env={**os.environ, "PATH": path},
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            return result.stderr.lower()

        command = ["run", "network/wifi", "--", "true"]
        path = os.environ["PATH"]
        (self.home / "uv").symlink_to(shutil.which("uv"))
        no_sops = str(self.home)
        no_terminal_message = error(path=path)
        no_uv_message = error(path="/nonexistent")
        no_sops_message = error(*command, path=no_sops)
        self.key.unlink()
        no_key_message = error(*command, path=path)
        return {
            "terminal": "terminal" in no_terminal_message,
            "uv": "uv" in no_uv_message,
            "sops": "sops" in no_sops_message,
            "key": "sops_age_key_file" in no_key_message,
        }

    @observes({"exit": 1, "value_private": True, "safe_message": True})
    def test_crash_during_password_submission_keeps_the_whole_terminal_private(self):
        self.describe("ACCOUNT")
        main = self.root / "tools/secret-manager/__main__.py"
        main.write_text("""
import os
from views.screens.dialogs import Prompt

def crash_on_submit(self, event):
    value = event.value
    if value != os.environ["TRIAL"]:
        raise ValueError("Did not receive the complete test input")
    raise RuntimeError(value)

Prompt.on_input_submitted = crash_on_submit
""" + main.read_text())
        env = {**os.environ, "TRIAL": self.secret}
        with terminal([self.launcher], env=env) as (process, master):
            output = read_until(master, b"ACCOUNT")
            os.write(master, b"e")
            output += read_until(master, b"Enter save")
            os.write(master, self.secret.encode() + b"\r")
            output += read_until(master)

        text = b" ".join(output.split())
        return {
            "exit": process.returncode,
            "value_private": self.secret.encode() not in output,
            "safe_message": (
                b"RuntimeError in __main__.py" in text
                and b"Details are hidden to keep values private." in text
            ),
        }

    @observes({"failed": True, "value_private": True, "location": True})
    def test_crash_after_show(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        main = self.root / "tools/secret-manager/__main__.py"
        main.write_text("""
import os
from views.screens.browser import Browser
original = Browser.on_key

def crash():
    value = os.environ["TRIAL"]
    os.write(2, b"CRASH-MARKER")
    raise RuntimeError(value)

def show_then_crash(self, event):
    original(self, event)
    if event.key == "s":
        self.set_timer(0.3, crash)

Browser.on_key = show_then_crash
""" + main.read_text())
        env = {**os.environ, "TRIAL": self.secret}
        with terminal([self.launcher], env=env) as (process, master):
            read_until(master, b"ACCOUNT")
            os.write(master, b"s")
            screen, tail = read_until(master).split(b"CRASH-MARKER", 1)
            self.assertIn(self.secret.encode(), screen)
            self.assertIn(b"keep values private", b" ".join(tail.split()))
        return {
            "failed": process.returncode != 0,
            "value_private": self.secret.encode() not in tail,
            "location": b"RuntimeError" in tail and b"__main__.py" in tail,
        }

    @observes({"failed": True, "value_private": True, "location": True})
    def test_crash_after_terminal_closes(self):
        main = self.root / "tools/secret-manager/__main__.py"
        main.write_text("""
import os
from views.screens.browser import Secrets
original = Secrets.run

def fail_after_close(self):
    self.call_after_refresh(self.exit)
    original(self)
    raise RuntimeError(os.environ["TRIAL"])

Secrets.run = fail_after_close
""" + main.read_text())
        env = {**os.environ, "TRIAL": self.secret}
        with terminal([self.launcher], env=env) as (process, master):
            output = read_until(master)
        return {
            "failed": process.returncode != 0,
            "value_private": self.secret.encode() not in output,
            "location": b"RuntimeError" in output and b"__main__.py" in output,
        }

    @observes({"failed": True, "value_private": True})
    def test_driver_panic_is_private(self):
        main = self.root / "tools/secret-manager/__main__.py"
        main.write_text("""
import os
from views.screens.browser import Secrets

def fail(self):
    self.call_after_refresh(self.panic, os.environ["TRIAL"])

Secrets.on_mount = fail
""" + main.read_text())
        env = {**os.environ, "TRIAL": self.secret}
        with terminal([self.launcher], env=env) as (process, master):
            output = read_until(master)
        return {
            "failed": process.returncode != 0,
            "value_private": self.secret.encode() not in output,
        }
