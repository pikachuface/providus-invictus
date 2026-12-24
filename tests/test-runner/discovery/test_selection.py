import os
import tempfile
import unittest
from pathlib import Path

from discovery.selection import select_tests

# Purpose:
#   Exercise discovery without importing any files it finds.


class ProjectSelectionTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(project.name)

        self.network = Path("tests/home/open-tofu/test_ports.py")
        self.docs = Path("tests/docs/test_links.py")
        self.create_file(self.network)
        self.create_file(self.docs)
        self.create_file(Path("tests/test-runner/test_runner.py"))
        self.create_file(Path("tests/test-runner/sub/test_cli.py"))

    def create_file(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def test_default_finds_nested_project_tests_only(self):
        """Default discovery - Finds nested project tests"""
        self.create_file(Path("tests/home/notes.py"))
        self.create_file(Path("tests/home/expected/test_copy.py"))
        self.create_file(Path("tests/simulation/test_trap.py"))
        self.create_file(Path(".cache/test-runner/test_output.py"))

        selected = select_tests([])

        self.assertEqual([self.docs, self.network], selected.files)

    def test_overlapping_directories_run_once_in_path_order(self):
        """Overlapping paths - Select each file once"""
        requested = [
            "tests/home/open-tofu",
            "tests/docs",
            "tests/home",
            "tests/docs",
        ]

        selected = select_tests(requested)

        self.assertEqual([self.docs, self.network], selected.files)

    def test_explicit_self_test_paths_stay_excluded(self):
        """Explicit self-test paths - Stay excluded"""
        requested = [
            "tests/test-runner",
            "tests/docs/../test-runner/sub",
            "tests/home",
        ]

        selected = select_tests(requested)

        self.assertEqual([self.network], selected.files)

    def test_explicit_fixture_descendant_stays_excluded(self):
        """Nested fixtures - Stay excluded"""
        self.create_file(Path("tests/home/simulation/a/test_x.py"))

        selected = select_tests(["tests/home/simulation/a"])

        self.assertEqual([], selected.files)

    def test_results_is_a_valid_project_name(self):
        """Results folders - Allow tests at any depth"""
        nested = Path("tests/docs/results/test_links.py")
        project = Path("tests/results/test_output.py")
        self.create_file(nested)
        self.create_file(project)

        requested = ["tests/docs/results", "tests/results"]
        selected = select_tests(requested)

        self.assertEqual([nested, project], selected.files)

    def test_report_folder_is_outside_tests(self):
        """Report directory - Rejects explicit selection"""
        self.create_file(Path(".cache/test-runner/test_output.py"))

        with self.assertRaisesRegex(ValueError, "folder in tests/"):
            select_tests([".cache/test-runner"])

    def test_report_all_invalid_paths_at_once(self):
        """Invalid paths - Reports every selection error"""
        requested = [
            "tests/home",
            "tests/missing",
            "tests/..",
            "tests/docs/test_links.py",
        ]

        with self.assertRaises(ValueError) as failure:
            select_tests(requested)

        message = str(failure.exception)
        self.assertIn("tests/missing", message)
        self.assertIn("tests/..", message)
        self.assertIn("tests/docs/test_links.py", message)

    def test_directory_link_cannot_select_self_tests(self):
        """Directory link - Cannot select self-tests"""
        alias = Path("tests/home/alias")
        target = Path("tests/test-runner").resolve()
        try:
            alias.symlink_to(target, target_is_directory=True)
        except OSError as error:
            self.skipTest(str(error))

        selected = select_tests(["tests/home"])
        self.assertEqual([self.network], selected.files)

        linked = select_tests([str(alias)])
        self.assertEqual([], linked.files)

    def test_linked_runner_folder_reserves_its_real_location(self):
        """Linked self-tests - Exclude their real directory"""
        runner = Path("tests/test-runner")
        actual = runner.rename("tests/shared")
        try:
            runner.symlink_to(actual.name, target_is_directory=True)
        except OSError as error:
            self.skipTest(str(error))

        selected = select_tests([])
        self.assertEqual([self.docs, self.network], selected.files)

        explicit = select_tests(["tests/test-runner"])
        self.assertEqual([], explicit.files)

    def test_hard_link_to_self_test_stays_excluded(self):
        """Hard link - Cannot select a self-test"""
        alias = Path("tests/home/test_alias.py")
        try:
            os.link("tests/test-runner/test_runner.py", alias)
        except OSError as error:
            self.skipTest(str(error))

        selected = select_tests(["tests/home"])
        self.assertEqual([self.network], selected.files)

    def test_scenario_root_alias_reserves_its_target(self):
        """Linked scenarios - Exclude the real directory too"""
        target = Path("tests/shared/lab/test_case.py")
        self.create_file(target)
        try:
            Path("tests/scenarios").symlink_to(
                "shared", target_is_directory=True
            )
        except OSError as error:
            self.skipTest(str(error))

        selected = select_tests([])
        self.assertEqual([self.docs, self.network], selected.files)

        selected = select_tests(["tests/shared/lab"])
        self.assertEqual([], selected.files)

    def test_unreadable_runner_cannot_release_a_hard_link(self):
        """Unreadable runner - Rejects uncertain links"""
        runner = Path("tests/test-runner")
        alias = Path("tests/home/test_alias.py")
        try:
            os.link(runner / "test_runner.py", alias)
        except OSError as error:
            self.skipTest(str(error))

        self.addCleanup(runner.chmod, 0o700)
        runner.chmod(0)
        if os.access(runner, os.R_OK):
            self.skipTest("Process can read restricted directories")

        selected = select_tests(["tests/home"])
        self.assertEqual([self.network], selected.files)
        self.assertIn(alias, selected.errors)

    def test_package_cannot_import_a_linked_self_test(self):
        """Linked package - Cannot import self-tests"""
        alias = Path("tests/home/__init__.py")
        target = Path("tests/test-runner/test_runner.py")
        try:
            alias.symlink_to(target.resolve())
        except OSError as error:
            self.skipTest(str(error))

        selected = select_tests(["tests/home/open-tofu"])
        self.assertEqual([], selected.files)
        self.assertTrue(selected.errors)
