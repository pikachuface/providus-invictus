import errno
import os
import resource
import signal
import subprocess

from ..fixtures.terminal import read_until, terminal
from ..fixtures.trial import Trial, observes


class RunTests(Trial):
    def command(self, *args, name="network/wifi", **options):
        return subprocess.run(
            [self.launcher, "run", name, "--", *args], cwd=self.home, text=True,
            capture_output=True, **options,
        )

    @observes({"exit": 0, "arguments": True, "extras": True, "private": True})
    def test_command_receives_exact_arguments_value_and_environment(self):
        from adapters.files import load
        from execution.save import set_value

        self.describe("ACCOUNT", "PATH")
        value = self.secret + " '\" $ % ü  "
        self.encrypt({"EXTRA": self.other, "PATH": "/unused"})
        set_value(load(self.root, "network/wifi"), "ACCOUNT", value)
        # A broken Textual import must not stop a command from starting.
        (self.root / "tools/secret-manager/textual.py").write_text("raise ImportError()")
        program = self.home / "observe"
        program.write_text("""#!/bin/sh
set -eu
[ "$PATH" = /unused ]
[ "$PWD" = "$HOME" ]
[ -z "${EXTRA+x}" ]
[ -z "${UV_PROJECT_ENVIRONMENT+x}" ]
[ "$OTHER" = kept ]
IFS= read -r expected
[ "$ACCOUNT" = "$expected" ]
printf '%s\\0' "$@"
""")
        program.chmod(0o700)

        result = self.command(
            "observe", "--", "-1", "", "two words", "$HOME", input=value + "\n",
            env={**os.environ, "OTHER": "kept", "PATH": f"{self.home}:{os.environ['PATH']}"},
        )
        output = result.stdout + result.stderr
        return {
            "exit": result.returncode,
            "arguments": result.stdout.split("\0") == ["--", "-1", "", "two words", "$HOME", ""],
            "extras": "EXTRA" in result.stderr and "template" in result.stderr,
            "private": self.secret not in output and self.other not in output,
        }

    @observes(["BLANK", "MISSING"])
    def test_missing_and_empty(self):
        self.describe("MISSING", "BLANK")
        self.encrypt({"BLANK": ""})
        env = {**os.environ, "MISSING": "inherited", "BLANK": "inherited"}

        result = self.command("touch", "started", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "started").exists())
        self.assertIn("./bin/secrets", result.stderr)
        return [name for name in ("BLANK", "MISSING") if name in result.stderr]

    @observes({"new": True, "last_entry_deleted": True})
    def test_empty_template_never_starts_command(self):
        from adapters.files import load
        from execution.save import create, delete_entry

        env = {**os.environ, "ACCOUNT": self.secret}
        create(self.root, "network/wifi")

        def refused():
            result = self.command("touch", "started", env=env)
            self.assertFalse((self.home / "started").exists(), "Command started with an empty template")
            self.assertNotEqual(result.returncode, 0)
            return "network/wifi" in result.stderr and "no entries yet" in result.stderr

        new = refused()
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        delete_entry(load(self.root, "network/wifi"), "ACCOUNT")
        return {"new": new, "last_entry_deleted": refused()}

    @observes({"failed": True, "named_blank": True, "command_blocked": True})
    def test_empty_alone_blocks_command(self):
        self.describe("BLANK")
        self.encrypt({"BLANK": ""})

        result = self.command("touch", "started")
        return {
            "failed": result.returncode != 0,
            "named_blank": "BLANK" in result.stderr,
            "command_blocked": not (self.home / "started").exists(),
        }

    @observes(["template", "group", "group"])
    def test_no_template_or_group(self):
        self.encrypt({"wan": {"gateway": self.secret}})
        reasons = []
        for names in ((), ("wan.gateway",), ("USER",)):
            if names:
                self.describe(*names)
            result = self.command("touch", "started")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((self.home / "started").exists())
            if not names:
                self.assertIn("./bin/secrets", result.stderr)
            reasons.extend(word for word in ("template", "group") if word in result.stderr.lower())
        return reasons

    @observes({"exit": 7, "same_process": True, "SIGPIPE": True, "SIGXFSZ": True})
    def test_terminal_process_and_signals(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        script = 'test -t 0 && test -t 1 && test -t 2 || exit 1; echo "answer?"; read a; echo "$$ $a"; exit 7'
        command = [self.launcher, "run", "network/wifi", "--", "sh", "-c", script]
        with terminal(command) as (process, master):
            read_until(master, b"answer?")
            os.write(master, b"yes\n")
            reply = read_until(master)

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        result = {"exit": process.returncode, "same_process": f"{process.pid} yes".encode() in reply}
        for name in ("PIPE", "XFSZ"):
            command = ["sh", "-c", f"kill -{name} $$; exit 83"]
            direct = subprocess.run(command)
            self.assertEqual(direct.returncode, -getattr(signal, "SIG" + name))
            result["SIG" + name] = self.command(*command).returncode == direct.returncode
        return result

    @observes({"zero": True, "false": True})
    def test_zero_and_false_need_text_instead_of_a_missing_value(self):
        self.describe("ACCOUNT")
        wrong_type = {}
        for label, value in (("zero", 0), ("false", False)):
            self.encrypt({"ACCOUNT": value})
            result = self.command("true")
            self.assertNotEqual(result.returncode, 0)
            wrong_type[label] = "ACCOUNT" in result.stderr and "text" in result.stderr
        return wrong_type

    @observes({
        "missing": True, "permissions": True, "interpreter": True,
        "directory": True, "not_directory": True, "too_long": True,
    })
    def test_launch_errors_name_command_and_reason_without_arguments(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        program = self.home / "observe"
        program.write_text("#!/no/such/interpreter\n")

        def reports(command, reason):
            result = self.command(command, self.other)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(self.other, result.stderr)
            self.assertNotIn(self.secret, result.stderr)
            return str(command) in result.stderr and os.strerror(reason) in result.stderr

        missing = reports("absent-program", errno.ENOENT)
        permissions = reports(program, errno.EACCES)
        program.chmod(0o700)
        interpreter = reports(program, errno.ENOENT)
        directory = reports("./", errno.EACCES)
        not_directory = reports("./observe/nope", errno.ENOTDIR)

        self.encrypt({"ACCOUNT": self.secret * 6000})
        return {
            "missing": missing,
            "permissions": permissions,
            "interpreter": interpreter,
            "directory": directory,
            "not_directory": not_directory,
            "too_long": reports("true", errno.E2BIG),
        }

    @observes({"explained_group": True, "command_blocked": True})
    def test_empty_group_is_still_a_group(self):
        self.describe("USER")
        self.encrypt({"USER": self.secret, "wan": {}})

        result = self.command("touch", "started")
        self.assertNotEqual(result.returncode, 0)
        return {
            "explained_group": "group" in result.stderr.lower(),
            "command_blocked": not (self.home / "started").exists(),
        }
