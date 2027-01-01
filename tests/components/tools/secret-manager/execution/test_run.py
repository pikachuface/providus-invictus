import os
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

    @observes({"exit": 0, "extras": True, "private": True})
    def test_exact_value_and_environment(self):
        from adapters.files import load
        from execution.save import set_value

        self.describe("ACCOUNT", "PATH")
        value = self.secret + " '\" $ % ü  "
        self.encrypt({"EXTRA": self.other, "PATH": "/unused"})
        set_value(load(self.root, "network/wifi"), "ACCOUNT", value)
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
[ "$1" = '$HOME' ]
""")
        program.chmod(0o700)

        result = self.command(
            "observe", "$HOME", input=value + "\n",
            env={**os.environ, "OTHER": "kept", "PATH": f"{self.home}:{os.environ['PATH']}"},
        )
        output = result.stdout + result.stderr
        return {"exit": result.returncode, "extras": "EXTRA" in result.stderr,
                "private": self.secret not in output and self.other not in output}

    @observes(["BLANK", "MISSING"])
    def test_missing_and_empty(self):
        self.describe("MISSING", "BLANK")
        self.encrypt({"BLANK": ""})
        env = {**os.environ, "MISSING": "inherited", "BLANK": "inherited"}

        result = self.command("touch", "started", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "started").exists())
        return [name for name in ("BLANK", "MISSING") if name in result.stderr]

    @observes([True, True, True])
    def test_empty_alone_blocks_command(self):
        self.describe("BLANK")
        self.encrypt({"BLANK": ""})

        result = self.command("touch", "started")
        return [result.returncode != 0, "BLANK" in result.stderr, not (self.home / "started").exists()]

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
            reasons.extend(word for word in ("template", "group") if word in result.stderr.lower())
        return reasons

    @observes([7, True, True])
    def test_terminal_process_and_signals(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        script = 'test -t 0 && test -t 1 && test -t 2 || exit 1; echo "answer?"; read a; echo "$$ $a"; exit 7'
        command = [self.launcher, "run", "network/wifi", "--", "sh", "-c", script]
        with terminal(command) as (process, master):
            read_until(master, b"answer?")
            os.write(master, b"yes\n")
            reply = read_until(master)

        pipe = self.command("sh", "-c", "kill -PIPE $$; exit 1")
        return [process.returncode, f"{process.pid} yes".encode() in reply,
                pipe.returncode == -signal.SIGPIPE]

    @observes([True, True])
    def test_empty_group_is_still_a_group(self):
        self.describe("USER")
        self.encrypt({"USER": self.secret, "wan": {}})

        result = self.command("touch", "started")
        self.assertNotEqual(result.returncode, 0)
        return ["group" in result.stderr.lower(), not (self.home / "started").exists()]
