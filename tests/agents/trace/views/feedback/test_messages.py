from tests.agents.trace.fixtures.trial import EXCLUDED, Trial


class FeedbackTests(Trial):
    def test_input_errors(self):
        """Feedback - Keep file names and input out of errors"""
        source = self.directory / f"{EXCLUDED}.json"

        for content, detail in [
            (None, "Check file locations and permissions."),
            (EXCLUDED, "Expected valid UTF-8 JSON with unique keys."),
            ("{}", "Check the input format and local dependencies."),
        ]:
            with self.subTest(detail=detail):
                if content is not None:
                    source.write_text(content)

                result = self.run_trace("select", source, self.output)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr, f"Trace failed. {detail}\n"
                )
                self.assertFalse(self.output.exists())

    def test_validation_before_publication(self):
        """Feedback - Report bad input before an output conflict"""
        self.data["reviewed"] = False
        self.output.write_text(EXCLUDED)

        result = self.select()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr,
            "Trace failed. Review the selected content "
            "before inclusion.\n",
        )
        self.assertEqual(self.output.read_text(), EXCLUDED)
