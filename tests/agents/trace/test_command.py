from stat import S_IMODE

from tests.agents.trace.fixtures.trial import EXCLUDED, Trial


class CommandTests(Trial):
    def test_regeneration(self):
        """Regeneration - Only retained evidence needs to survive"""
        self.accepted()
        first = self.directory / "first.html"
        result = self.run_trace("render", self.output, first)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(S_IMODE(first.stat().st_mode), 0o600)
        self.assertIn("Count all parcels.", first.read_text())
        self.assertNotIn(EXCLUDED, first.read_text())

        self.source.rename(self.directory / "offline-source")
        self.lead.rename(self.directory / "offline-lead")
        self.case.rename(self.directory / "offline-case")
        self.environment["PATH"] = str(self.directory)
        second = self.directory / "second.html"
        result = self.run_trace("render", self.output, second)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_existing_file(self):
        """Retention - Do not overwrite any existing file"""
        self.output.write_text(EXCLUDED)

        result = self.select()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_text(), EXCLUDED)
        self.assertNotIn(EXCLUDED, result.stderr)
