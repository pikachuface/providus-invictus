import io
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from select import PIPE_BUF
from unittest.mock import patch

from execution.progress import Progress
from reporting.live_display import LiveDisplay


class Output(io.StringIO):
    def __init__(self, tty=False):
        super().__init__()
        self.tty = tty
        self.flushed = ""

    def isatty(self):
        return self.tty

    def flush(self):
        self.flushed = self.getvalue()


class ProgressTests(unittest.TestCase):
    def test_full_pipe_drops_only_the_live_notice(self):
        """A stalled reader cannot delay the next worker decision."""
        reader, writer = os.pipe()
        with os.fdopen(writer, "w") as stream:
            display = LiveDisplay("Scenarios", stream)
            with ThreadPoolExecutor(max_workers=1) as pool:
                try:
                    display.scenario_started("test.py", "Case.first")
                    os.set_blocking(reader, False)
                    line = os.read(reader, PIPE_BUF)
                    self.assertEqual(
                        b"Started test.py  Case.first\n", line
                    )

                    os.set_blocking(writer, False)
                    with self.assertRaises(BlockingIOError):
                        while True:
                            os.write(writer, b"x" * PIPE_BUF)
                    os.set_blocking(writer, True)

                    notice = pool.submit(
                        display.scenario_started,
                        "test.py",
                        "Case.next",
                    )
                    notice.result(timeout=2)
                    self.assertTrue(os.get_blocking(writer))
                finally:
                    # Release even a blocked writer before joining.
                    os.close(reader)

    def test_deferred_results_keep_the_original_labels(self):
        """Deferred callbacks - Match each result to its step"""
        output = Output()
        progress = Progress(1, LiveDisplay("Network", output))
        progress.start_test("Router")
        progress.start_step("Gateway")
        progress.start_step("Access point")

        progress.finish_step("Gateway", "FAIL")
        progress.finish_step("Access point", "ERROR")
        progress.finish_test("ERROR")

        text = output.getvalue()
        self.assertRegex(text, r"\n  Gateway +\[FAIL\]")
        self.assertRegex(text, r"\n  Access point +\[ERROR\]")

    def setUp(self):
        environment = patch.dict(
            os.environ, TERM="xterm", COLUMNS="60"
        )
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("NO_COLOR", None)

        clock = patch("execution.progress.monotonic", return_value=0)
        self.now = clock.start()
        self.addCleanup(clock.stop)

    def test_case_is_visible_before_setup_without_steps(self):
        """Slow setup - Shows the test before it starts"""
        output = Output()
        with patch("sys.stderr", output):
            display = LiveDisplay("Component tests")
            progress = Progress(58, display)
        title = "tools/test-runner - Missing file - Reports an error"

        progress.start_test(title)

        self.assertFalse(progress.view.interactive)
        header, label = output.flushed.splitlines()
        self.assertRegex(header, r"^Component tests +1/58$")
        self.assertEqual(title, label)

        self.now.return_value = 2.5
        message = "tests/components/test_file.py:15\nMissing"
        progress.finish_test("ERROR", message)
        text = output.getvalue()
        self.assertIn("ERROR  2.50s", text)
        location = "tests/components/test_file.py:15"
        self.assertIn(f"  {location}\n  Missing", text)

    def test_only_the_running_line_is_cleared_on_a_terminal(self):
        """Live terminal - Replaces only the active line"""
        output = Output(tty=True)
        os.environ["NO_COLOR"] = "1"
        progress = Progress(1, LiveDisplay("Network", output))

        progress.start_test("Router")
        self.assertTrue(progress.view.interactive)
        self.assertTrue(output.flushed.endswith("[RUNNING]"))

        progress.start_step("Connect")
        self.assertIn("[RUNNING]\r\033[2K  Connect", output.flushed)
        self.assertTrue(output.flushed.endswith("[RUNNING]"))

        self.now.return_value = 3.25
        progress.finish_step("Connect", "OK")
        progress.start_step("Read")
        progress.finish_step("Read", "FAIL", "Missing port")
        progress.finish_step("Apply", "BLOCKED")
        progress.finish_test("FAIL")

        text = output.getvalue()
        clear = "\r\033[2K"
        self.assertEqual(3, text.count(clear))
        self.assertNotIn("\033", text.replace(clear, ""))
        self.assertIn("[OK]\n  Read", text)
        self.assertIn("[FAIL]\n    Missing port\n  Apply", text)
        self.assertIn("[BLOCKED]\nFAILED  3.25s", text)
        self.assertEqual(2, text.count("3.25s"))

        rows = text.replace(clear, "\n").splitlines()
        columns = {row.index("[") for row in rows if "[" in row}
        self.assertEqual(1, len(columns))

    def test_only_capable_terminals_use_color(self):
        """Status colours - Respect terminal capabilities"""
        output = Output(tty=True)
        progress = Progress(1, LiveDisplay("Network", output))
        progress.start_test("Router")
        progress.start_step("Connect")
        progress.finish_step("Connect", "OK")
        progress.finish_test("PASS")

        text = output.getvalue()
        self.assertIn("\033[32m[OK]\033[0m", text)
        self.assertIn("\033[32mPASSED\033[0m", text)

    def test_redirected_and_dumb_terminals_keep_plain_steps(self):
        """Plain output - Preserves step details"""
        for tty, term in [(False, "xterm"), (True, "dumb")]:
            with self.subTest(tty=tty, term=term):
                os.environ["TERM"] = term
                output = Output(tty)
                progress = Progress(1, LiveDisplay("Network", output))
                self.assertFalse(progress.view.interactive)

                progress.start_test("Router")
                progress.start_step("Read port")
                self.assertIn("Read port", output.flushed)

                progress.finish_step("Read port", "ERROR")
                progress.finish_step("Retry", "BLOCKED")
                progress.finish_test("ERROR")
                text = output.getvalue()
                self.assertNotRegex(text, r"[\r\033]")
                self.assertEqual(1, text.count("Read port"))
                self.assertRegex(text, r"  Read port +\[ERROR\]")
                self.assertRegex(text, r"  Retry +\[BLOCKED\]")

    def test_narrow_output_preserves_labels_and_locations(self):
        """Narrow terminal - Keeps file locations intact"""
        os.environ["COLUMNS"] = "18"
        os.environ["NO_COLOR"] = "1"
        output = Output(tty=True)
        display = LiveDisplay("Component tests", output)
        progress = Progress(12, display)
        source = "tests/components/network/test_missing.py:38"

        progress.start_test("Missing file result")
        progress.start_step("Find missing file")
        active = output.flushed.split("\r\033[2K")[-1]
        self.assertLessEqual(len(active.splitlines()[-1]), 18)
        self.assertTrue(active.endswith("[RUNNING]"))

        progress.finish_step("Find missing file", "FAIL", source)
        progress.finish_test("FAIL")
        progress.finish()

        text = output.getvalue()
        self.assertIn("1/12", text)
        self.assertIn("Find missing file", " ".join(text.split()))
        self.assertIn(source, text)
        self.assertIn("FAILED", text)
        self.assertIn("TEST RESULTS", text)

    def test_slow_step_fits_after_terminal_shrinks(self):
        """Terminal resize - Keeps elapsed time visible"""
        os.environ["NO_COLOR"] = "1"
        output = Output(tty=True)
        output.fileno = lambda: 8
        progress = Progress(1, LiveDisplay("Network", output))

        with patch("os.get_terminal_size") as size:
            size.return_value = os.terminal_size((40, 20))
            progress.start_test("Router")
            size.assert_called_with(output.fileno())
            self.assertIn("1/1", output.flushed.splitlines()[0])

            size.return_value = os.terminal_size((14, 20))
            progress.start_step("Read port")
            self.now.return_value = 2
            progress.finish_step("Read port", "ERROR")
            progress.finish_test("ERROR")

        text = output.getvalue().split("\r\033[2K")[-1]
        self.assertIn("[ERROR]", text)
        self.assertEqual(2, text.count("2.00s"))
        for line in text.splitlines():
            self.assertTrue(line.strip())
            self.assertLessEqual(len(line), 14)

    def test_file_details_cannot_control_the_terminal(self):
        """Control characters - Cannot move the cursor"""
        os.environ["COLUMNS"] = "24"
        output = Output()
        progress = Progress(0, LiveDisplay("Network", output))
        source = "tests/components/home lab/test_ports.py:38"

        progress.issue("Import", "ERROR", source + "\n\033[2J\udcff")
        progress.finish()

        text = output.getvalue()
        self.assertIn(source, text)
        self.assertNotIn("\033", text)
        self.assertIn(r"\udcff", text)

    def test_long_issue_labels_do_not_split_short_counts(self):
        """Long labels - Keep summary counts together"""
        os.environ["COLUMNS"] = "18"
        output = Output()
        progress = Progress(0, LiveDisplay("Network", output))
        progress.issue("Import", "ERROR", "Missing file")

        progress.finish()

        text = output.getvalue()
        self.assertRegex(text, r"\nTotal: +0\n")
        self.assertRegex(text, r"\nErrors: +0\n")
        self.assertRegex(text, r"\nDuration: +0\.00s\n")

    def test_issues_and_steps_do_not_inflate_test_totals(self):
        """Steps and setup errors - Keep totals accurate"""
        output = Output()
        progress = Progress(4, LiveDisplay("Network", output))
        source = "tests/components/broken.py:5"
        progress.issue("Import", "ERROR", source)
        progress.issue("Fixture", "SKIP", "No gateway")
        progress.start_test("Ping")
        progress.start_step("Send")
        progress.finish_step("Send", "SKIP")
        progress.finish_test("PASS")
        for status in ("FAIL", "ERROR", "SKIP"):
            progress.start_test("Router")
            progress.finish_test(status)

        self.now.return_value = 12.75
        progress.finish(".cache/test-runner/overview.md")

        cases, summary = output.getvalue().split("TEST RESULTS")
        self.assertIn(source, cases)
        self.assertIn("No gateway", cases)
        self.assertIn("1/4", cases)
        self.assertIn("4/4", cases)
        self.assertIn("[SKIP]", cases)
        for label in ("Passed", "Failed", "Errors", "Skipped"):
            self.assertRegex(summary, rf"\n{label}: +1\n")
        self.assertRegex(summary, r"\nTotal: +4\n")
        self.assertRegex(summary, r"\nErrors outside tests: +1\n")
        self.assertRegex(summary, r"\nSkips outside tests: +1\n")
        self.assertRegex(summary, r"\nDuration: +12\.75s\n")
        self.assertIn(".cache/test-runner/overview.md", summary)

    def test_expected_failures_and_unexpected_successes(self):
        """Unexpected success - Counts as a failed test"""
        output = Output()
        progress = Progress(2, LiveDisplay("Network", output))
        for status in ("EXPECTED FAILURE", "UNEXPECTED SUCCESS"):
            progress.start_test("Router")
            progress.finish_test(status)

        progress.finish()

        cases, summary = output.getvalue().split("TEST RESULTS")
        self.assertIn("EXPECTED FAILURE", cases)
        self.assertIn("UNEXPECTED SUCCESS", cases)
        self.assertRegex(summary, r"\nExpected failures: +1\n")
        self.assertRegex(summary, r"\nFailed: +1\n")
        self.assertNotIn("Report:", summary)
