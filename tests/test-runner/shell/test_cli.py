import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from discovery.paths import REPOSITORY
from shell import cli


class ArgumentTests(unittest.TestCase):
    def parse(self, *arguments):
        argv = ["tools/test-runner", *arguments]
        with patch.object(sys, "argv", argv):
            return cli.parse_arguments()

    def test_project_keeps_original_directory_arguments(self):
        """Project mode - Keeps selected paths intact"""
        self.assertEqual([], self.parse().directories)
        paths = ["tests/home site", "tests/lab/open-tofu"]

        args = self.parse(*paths)

        self.assertEqual(paths, args.directories)
        self.assertIs(args.self_test, False)
        self.assertIs(args.mock_test, False)

    def test_standalone_modes(self):
        """Standalone modes - Select the requested suite"""
        own = self.parse("--self-test")
        self.assertIs(own.self_test, True)
        self.assertIs(own.mock_test, False)
        self.assertEqual([], own.directories)

        preview = self.parse("--mock-test")
        self.assertIs(preview.self_test, False)
        self.assertIs(preview.mock_test, True)
        self.assertEqual([], preview.directories)

    def usage_error(self, *arguments):
        errors = StringIO()
        with redirect_stderr(errors):
            with self.assertRaises(SystemExit) as stopped:
                self.parse(*arguments)
        self.assertEqual(2, stopped.exception.code)
        return errors.getvalue()

    def test_modes_must_stand_alone(self):
        """Conflicting modes - Rejects the command"""
        extra_arguments = [
            "--self-test",
            "--mock-test",
            "--help",
        ]
        for mode in ("--self-test", "--mock-test"):
            for other in extra_arguments:
                with self.subTest(mode=mode, other=other):
                    error = self.usage_error(mode, other)
                    self.assertIn(mode, error)

    def test_directory_conflict_names_the_mode(self):
        """Directory conflict - Names the incompatible option"""
        for mode in ("--self-test", "--mock-test"):
            message = f"{mode} cannot take directories."
            self.assertIn(message, self.usage_error(mode, "tests"))
            self.assertIn(message, self.usage_error("tests", mode))

    def test_help_names_the_invoked_launcher_and_modes(self):
        """Help - Shows the launcher and available modes"""
        launcher = "../home lab/tests/run-tests.sh"
        output = StringIO()
        with patch.dict(os.environ, TEST_RUNNER_LAUNCHER=launcher):
            with redirect_stdout(output):
                with self.assertRaises(SystemExit) as exit:
                    self.parse("--help")

        self.assertEqual(0, exit.exception.code)
        help_text = output.getvalue()
        self.assertIn(f"'{launcher}'", help_text)
        self.assertIn("--mock-test", help_text)
        self.assertIn("--self-test", help_text)
        self.assertIn(".cache/test-runner/overview.md", help_text)
        self.assertNotIn("tests/results/", help_text)


class EmptySelectionTests(unittest.TestCase):
    def message(self, launcher, *directories):
        output = StringIO()
        with patch.dict(os.environ, TEST_RUNNER_LAUNCHER=launcher):
            with redirect_stdout(output):
                cli.print_empty_selection(list(directories))
        return output.getvalue()

    def test_default_root_and_relative_shell_commands(self):
        """Empty selection - Shows the test root and help"""
        launcher = "./home lab/tests/run-tests.sh"
        with patch.object(Path, "home", return_value=REPOSITORY):
            message = self.message(launcher)

        self.assertIn("ZERO TESTS were found under:", message)
        self.assertIn("~/tests/", message)
        self.assertIn("Help", message)
        self.assertIn(f"'{launcher}' -h", message)
        self.assertIn(f"'{launcher}' --help", message)
        self.assertIn(f"'{launcher}' --self-test", message)
        manual = "./home lab/tools/test-runner/shell/run-tests.1"
        self.assertIn(f"man '{manual}'", message)
        self.assertNotIn(f"man '{launcher}'", message)

    def test_shell_launched_from_tests_directory(self):
        """Local launcher - Keeps the relative manual path"""
        message = self.message("run-tests.sh")

        self.assertIn("./run-tests.sh --help", message)
        manual = "../tools/test-runner/shell/run-tests.1"
        self.assertIn(f"man {manual}", message)

    def test_launcher_outside_checkout(self):
        """External invocation - Keeps the path to the checkout"""
        message = self.message("../repo/tests/run-tests.sh")

        self.assertIn("../repo/tests/run-tests.sh -h", message)
        manual = "../repo/tools/test-runner/shell/run-tests.1"
        self.assertIn(f"man {manual}", message)

    def test_relative_powershell_command_keeps_its_prefix(self):
        """PowerShell - Keeps the relative invocation path"""
        launcher = r"..\tests\run-tests.ps1"
        message = self.message(launcher)

        self.assertIn(f"{launcher} --help", message)
        self.assertNotIn("man ", message)

    def test_absolute_roots_and_powershell_quoting(self):
        """Quoted paths - Produces usable PowerShell commands"""
        first = REPOSITORY / "tests/home lab"
        second = REPOSITORY / "tests/remote"
        launcher = r"C:\Pat's lab\tests\run-tests.ps1"
        paths = ["tests/home lab", str(second)]
        with patch.object(Path, "home", return_value=first):
            message = self.message(launcher, *paths)

        self.assertIn("~/", message)
        self.assertIn(second.as_posix(), message)
        command = r"& 'C:\Pat''s lab\tests\run-tests.ps1'"
        self.assertIn(f"{command} -h", message)
        self.assertIn(f"{command} --help", message)
        self.assertNotIn("man ", message)

    def test_direct_python_has_no_manual_command(self):
        """Python entry point - Offers Python help"""
        with patch.object(sys, "argv", ["../tools/test-runner"]):
            message = self.message("")

        self.assertIn("../tools/test-runner --help", message)
        self.assertNotIn("man ", message)


class GeneratedHelpTests(unittest.TestCase):
    def test_hidden_report_path_is_text(self):
        """Manual - A leading dot cannot start a roff command"""
        source = cli.man_text(".cache/test-runner/overview.md")

        self.assertEqual(r"\&.cache/test\-runner/overview.md", source)

    def test_checked_in_page_matches_command_help(self):
        """Manual - Matches the command help"""
        page = REPOSITORY / "tools/test-runner/shell/run-tests.1"
        self.assertEqual(
            cli.render_man_page(),
            page.read_text(encoding="utf-8"),
            "Regenerate the manual with the command in its header.",
        )

    def test_completion_files_match_command_help(self):
        """Tab completion - Both shells match the current options"""
        folder = REPOSITORY / "tools/test-runner/shell/completions"
        files = cli.render_completions()
        expected = {"run-tests.bash", "run-tests.zsh"}
        self.assertEqual(expected, set(files))
        for name, source in files.items():
            with self.subTest(name=name):
                path = folder / name
                self.assertEqual(
                    source,
                    path.read_text(encoding="utf-8"),
                    "Regenerate with the command in the header.",
                )

    def test_completion_flags_and_descriptions(self):
        """Tab completion - Every flag has its help text in Zsh"""
        files = cli.render_completions()
        flags = dict(cli.MODES)
        flags.update(dict.fromkeys(cli.HELP_FLAGS, cli.HELP_TEXT))
        bash_words = files["run-tests.bash"].replace(";", " ").split()

        for flag, description in flags.items():
            self.assertIn(flag, bash_words)
            entry = f"{flag}:{description}"
            self.assertIn(entry, files["run-tests.zsh"])
