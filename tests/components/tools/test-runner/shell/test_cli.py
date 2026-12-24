import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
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
        paths = [
            "tests/components/home site",
            "tests/components/lab/open-tofu",
        ]

        args = self.parse(*paths)

        self.assertEqual(paths, args.directories)
        self.assertIs(args.self_test, False)
        self.assertIs(args.mock_test, False)
        self.assertIs(args.scenarios, False)
        self.assertIs(args.verify, False)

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

        scenarios = self.parse("--scenarios")
        self.assertIs(scenarios.scenarios, True)
        self.assertIs(scenarios.self_test, False)
        self.assertIs(scenarios.mock_test, False)
        self.assertEqual([], scenarios.directories)

        verify = self.parse("--verify")
        self.assertIs(verify.verify, True)
        self.assertIs(verify.scenarios, False)
        self.assertEqual([], verify.directories)

    def usage_error(self, *arguments):
        errors = StringIO()
        with redirect_stderr(errors):
            with self.assertRaises(SystemExit) as stopped:
                self.parse(*arguments)
        self.assertEqual(2, stopped.exception.code)
        return errors.getvalue()

    def test_modes_must_stand_alone(self):
        """Conflicting modes - Rejects the command"""
        extra_arguments = [*cli.MODES, *cli.HELP_FLAGS, "--"]
        for mode in cli.MODES:
            for other in extra_arguments:
                with self.subTest(mode=mode, other=other):
                    error = self.usage_error(mode, other)
                    self.assertIn(mode, error)

    def test_directory_conflict_names_the_mode(self):
        """Directory conflict - Names the incompatible option"""
        for mode in ("--self-test", "--mock-test", "--verify"):
            message = f"{mode} cannot take directories."
            self.assertIn(message, self.usage_error(mode, "tests"))
            self.assertIn(message, self.usage_error("tests", mode))

    def test_scenario_opt_in_precedes_all_directories(self):
        """Scoped opt-in - Requires the flag first and only once"""
        paths = ["tests/scenarios/home lab", "tests/scenarios/other"]
        args = self.parse("--scenarios", *paths)
        self.assertTrue(args.scenarios)
        self.assertEqual(paths, args.directories)

        self.usage_error(*paths, "--scenarios")
        self.usage_error("--scenarios", *paths, "--scenarios")
        self.usage_error("--scenarios", *paths, "--help")
        self.usage_error("--scenarios", "--", *paths)

    def test_scenarios_requires_the_complete_flag(self):
        """Scenario opt-in - Rejects an abbreviated option"""
        self.usage_error("--scenario")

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
        self.assertIn("--scenarios [DIRECTORY ...]", help_text)
        self.assertIn("--verify", help_text)
        self.assertIn("manifest.json", help_text)
        self.assertIn("tests/scenarios/", help_text)
        # argparse can wrap the report path after the hyphen.
        unwrapped = help_text.replace("-\n", "-")
        self.assertIn(".cache/test-runner/overview.md", unwrapped)
        self.assertIn("tests/components/", help_text)
        runner = "tests/components/tools/test-runner/"
        self.assertIn(runner, unwrapped)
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
        self.assertIn("~/tests/components/", message)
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

    def test_absolute_paths_keep_the_checkout_location(self):
        """Absolute paths - Quote the launcher and manual"""
        first = REPOSITORY / "tests/components/home lab"
        second = REPOSITORY / "tests/components/remote"
        launcher = "/home/my lab/tests/run-tests.sh"
        paths = ["tests/components/home lab", str(second)]
        with patch.object(Path, "home", return_value=first):
            message = self.message(launcher, *paths)

        self.assertIn("~/", message)
        self.assertIn(second.as_posix(), message)
        self.assertIn(f"'{launcher}' --help", message)
        manual = "/home/my lab/tools/test-runner/shell/run-tests.1"
        self.assertIn(f"man '{manual}'", message)

    def test_direct_python_has_no_manual_command(self):
        """Python entry point - Offers Python help"""
        with patch.object(sys, "argv", ["../tools/test-runner"]):
            message = self.message("")

        self.assertIn("../tools/test-runner --help", message)
        self.assertNotIn("man ", message)


class GeneratedHelpTests(unittest.TestCase):
    def test_manual_lists_both_launchers(self):
        """Manual - Either command accepts the same arguments"""
        page = cli.render_man_page()
        self.assertIn(r"\-\-verify", page)
        self.assertIn(r"\-\-scenarios [DIRECTORY ...]", page)
        self.assertIn("manifest.json", page)
        for launcher in (r"bin/run\-tests", r"tests/run\-tests.sh"):
            self.assertIn(launcher, page)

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

    def test_completions_omit_scenario_paths(self):
        """Directory completion - Hides the reserved tree only"""
        for source in cli.render_completions().values():
            self.assertIn("tests/scenarios", source)
            self.assertNotIn("*/scenarios/*", source)


class CompletionTests(unittest.TestCase):
    def run_completion(self, shell, options, query, directories=()):
        if not shutil.which(shell):
            self.skipTest(f"{shell} is unavailable")

        folder = Path("tools/test-runner/shell/completions")
        command = 'source "$1" || exit 1\n' + query
        with TemporaryDirectory() as home:
            script = folder / f"run-tests.{shell}"
            destination = Path(home) / script
            destination.parent.mkdir(parents=True)
            shutil.copy(REPOSITORY / script, destination)
            for directory in directories:
                (Path(home) / directory).mkdir(parents=True)

            run = subprocess.run(
                [
                    shell,
                    *options,
                    "-c",
                    command,
                    shell,
                    destination,
                ],
                cwd=home,
                env={"HOME": home, "PATH": os.environ["PATH"]},
                capture_output=True,
                encoding="utf-8",
            )
        self.assertEqual(0, run.returncode, run.stderr)
        return run.stdout

    def test_bash_registration(self):
        """Bash - Registers completion for both commands"""
        entries = self.run_completion(
            "bash",
            ["--noprofile", "--norc"],
            "complete -p run-tests run-tests.sh",
        )
        for name in ("run-tests", "run-tests.sh"):
            self.assertIn(f"-F _complete_run_tests {name}\n", entries)

    def test_zsh_registration(self):
        """Zsh - Registers completion for both commands"""
        entries = self.run_completion(
            "zsh",
            ["-f"],
            'print -rl -- "${_comps[run-tests]}" '
            '"${_comps[run-tests.sh]}"',
        )
        self.assertEqual("_complete_run_tests\n" * 2, entries)

    def test_completion_offers_only_component_directories(self):
        """Tab completion - Both shells hide reserved directories"""
        bash = """
COMP_CWORD=1
for prefix in tests/ tests/components/tools/; do
    COMP_WORDS=(run-tests "$prefix")
    _complete_run_tests
    printf '%s\\n' "${COMPREPLY[@]}"
done
"""
        zsh = """
compadd() { shift 3; print -rl -- "$@"; }
CURRENT=2
for PREFIX in tests/ tests/components/tools/; do
    words=(run-tests "$PREFIX")
    _complete_run_tests
done
"""
        directories = [
            "tests/components/tools/agents",
            "tests/components/tools/test-runner/discovery",
            "tests/components/tools/scenarios",
            "tests/scenarios/tools/lab",
            "tests/other",
        ]
        expected = [
            "tests/components",
            "tests/components/tools/agents",
            "tests/components/tools/scenarios",
        ]
        for shell, options, query in (
            ("bash", ["--noprofile", "--norc"], bash),
            ("zsh", ["-f"], zsh),
        ):
            with self.subTest(shell=shell):
                output = self.run_completion(
                    shell, options, query, directories
                )
                paths = output.splitlines()
                if shell == "bash":
                    paths = [path.removesuffix("/") for path in paths]
                self.assertCountEqual(expected, paths)

    def test_shell_suggestions_follow_the_selected_suite(self):
        """Directory completion - Opt in once for every argument"""
        bash = r"""
suggest() {
    COMP_WORDS=(run-tests.sh "$@")
    COMP_CWORD=$#
    _complete_run_tests
    for item in "${COMPREPLY[@]}"; do
        printf '%s\n' "${item%/}"
    done
}
"""
        zsh = r"""
compadd() { shift 3; (( $# )) && print -rl -- "$@"; return 0; }
suggest() {
    words=(run-tests.sh "$@")
    CURRENT=$#words
    PREFIX=$words[CURRENT]
    _complete_run_tests
}
"""
        queries = """
suggest --scenarios tests/
suggest --scenarios tests/scenarios/tools/
suggest --scenarios tests/scenarios/tools/lab ./tests/scenarios/
suggest --scenarios tests/components/
suggest --verify tests/
suggest --self-test tests/
suggest --mock-test tests/
suggest tests/components//tools/
suggest tests/components/./tools/
"""
        directories = [
            "tests/components/tools/agents",
            "tests/components/tools/test-runner/discovery",
            "tests/scenarios/tools/lab",
            "tests/scenarios/tools/Simulation",
            "tests/scenarios/tools/expected",
            "tests/scenarios/tools/__pycache__",
        ]
        expected = [
            "tests/scenarios",
            "tests/scenarios/tools/lab",
            "./tests/scenarios/tools",
            "tests/components//tools/agents",
            "tests/components/./tools/agents",
        ]
        for shell, options, query in (
            ("bash", ["--noprofile", "--norc"], bash),
            ("zsh", ["-f"], zsh),
        ):
            with self.subTest(shell=shell):
                output = self.run_completion(
                    shell, options, query + queries, directories
                )
                self.assertEqual(expected, output.splitlines())
