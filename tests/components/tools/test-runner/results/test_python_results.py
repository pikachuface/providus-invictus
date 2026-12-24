import unittest

from results.python_results import PythonResults

# Purpose:
#   Verify the reported outcomes of deliberate failures without
#   including them in the runner's own test suite.


class PythonResultsTests(unittest.TestCase):
    def collect(self, scenario):
        suite = unittest.TestLoader().loadTestsFromTestCase(scenario)
        results = PythonResults()

        suite.run(results)

        return results.items

    def test_named_case_keeps_its_label_without_live_progress(self):
        """Named case - Keeps its title in the saved result"""
        class NetworkTests(unittest.TestCase):
            def test_settings(self):
                """Valid port - Accepts the setting"""
                pass

        NetworkTests.__module__ = (
            "tests.components.infrastructure.home_network.test_ports"
        )
        result, = self.collect(NetworkTests)

        expected = (
            "infrastructure/home_network - Valid port - "
            "Accepts the setting"
        )
        self.assertEqual(expected, result.label)

    def test_blank_title_falls_back_to_the_raw_method_name(self):
        """Underscores alone - Keep a distinct title for each case"""
        class GuardedTests(unittest.TestCase):
            def test_(self):
                pass

            def test___(self):
                pass

        GuardedTests.__module__ = "tests.scenarios.tools.lab.test_lab"
        for method in ("test_", "test___"):
            with self.subTest(method=method):
                results = PythonResults()
                results.startTest(GuardedTests(method))
                self.assertEqual(
                    f"tools/lab - {method}", results.active_title
                )

    def test_subtests_keep_their_own_diagnostics(self):
        """Subtests - Keep separate diagnostics"""
        class NetworkTests(unittest.TestCase):
            def test_settings(self):
                with self.subTest(field="gateway"):
                    self.fail("Simulated invalid gateway")

                with self.subTest(field="address"):
                    self.skipTest("No address configured")

                with self.subTest(field="prefix"):
                    pass

        parent, = self.collect(NetworkTests)

        self.assertEqual("FAIL", parent.summary())
        # Older unittest versions report skips before failures.
        fields = {child.label: child for child in parent.children}
        self.assertEqual(3, len(fields))
        gateway = fields["(field='gateway')"]
        self.assertEqual("FAIL", gateway.status)
        self.assertIn("invalid gateway", gateway.messages[0])

        address = fields["(field='address')"]
        self.assertEqual("SKIP", address.status)
        self.assertEqual(["No address configured"], address.messages)

        prefix = fields["(field='prefix')"]
        self.assertEqual("PASS", prefix.status)
        self.assertEqual([], prefix.messages)

    def test_skipped_and_expected_failures_stay_distinct(self):
        """Skipped tests - Differ from expected failures"""
        class ExampleTests(unittest.TestCase):
            @unittest.expectedFailure
            def test_known_failure(self):
                self.fail("Simulated known failure")

            @unittest.skip("Unavailable locally")
            def test_remote(self):
                pass

            @unittest.expectedFailure
            def test_unexpected_success(self):
                pass

        known, skipped, unexpected = self.collect(ExampleTests)

        self.assertEqual("EXPECTED FAILURE", known.summary())
        self.assertEqual("SKIP", skipped.summary())
        self.assertEqual("UNEXPECTED SUCCESS", unexpected.summary())

    def test_setup_error_before_first_case(self):
        """Setup error - Reports the affected class"""
        class SetupTests(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError("Simulated setup error")

            def test_unreachable(self):
                self.fail("Simulated setup should have failed")

        setup, = self.collect(SetupTests)

        self.assertEqual("ERROR", setup.summary())
        self.assertIn("setUpClass", setup.label)
        self.assertIn("Simulated setup error", setup.messages[0])

    def test_teardown_error_after_passing_subtest(self):
        """Teardown error - Overrides passing subtests"""
        class CleanupTests(unittest.TestCase):
            def test_success(self):
                with self.subTest():
                    pass

            def tearDown(self):
                raise RuntimeError("Simulated teardown error")

        parent, = self.collect(CleanupTests)

        self.assertEqual("ERROR", parent.summary())
        self.assertEqual("PASS", parent.children[0].summary())
        self.assertIn("Simulated teardown error", parent.messages[0])

    def test_skipped_cleanup_preserves_original_failure(self):
        """Skipped cleanup - Preserves earlier failures"""
        class CleanupTests(unittest.TestCase):
            def test_settings(self):
                self.fail("Simulated invalid setting")

            def tearDown(self):
                self.skipTest("Nothing to clean up")

        parent, = self.collect(CleanupTests)

        self.assertEqual("FAIL", parent.summary())
        self.assertIn("invalid setting", "\n".join(parent.messages))
