import json
from stat import S_IMODE

from tests.agents.trace.fixture import EXCLUDED, Trial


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

    def test_bad_evidence(self):
        """Regeneration - Check retained fields before rendering"""
        target = self.directory / "report.html"
        for field in ("text", "source", "text_sha256"):
            with self.subTest(field=field):
                record = self.report["observations"][0]
                original = record.copy()
                record[field] = EXCLUDED
                self.output.write_text(json.dumps(self.report))

                result = self.run_trace("render", self.output, target)
                self.assertNotEqual(result.returncode, 0)
                log = result.stdout + result.stderr
                self.assertNotIn(EXCLUDED, log)
                self.assertFalse(target.exists())
                self.report["observations"][0] = original

    def test_wrong_diff(self):
        """Regeneration - Verify the hunk and the selected line"""
        for field, value in [
            ("diff", self.change["diff"].replace("len", "sum")),
            ("parent", "4" * 40),
            ("revision", "5" * 40),
            ("path", "other.py"),
            ("side", "old"),
            ("line", 1234),
            ("line", 1),
        ]:
            with self.subTest(field=field, value=value):
                change = {**self.change, field: value}
                report = dict(self.report, changes=[change])
                self.output.write_text(json.dumps(report))
                target = self.directory / f"{field}-{value == 1}.html"

                result = self.run_trace("render", self.output, target)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())

    def test_observed_type(self):
        """Regeneration - Reject incompatible structural types"""
        entry = self.report["observations"][1]
        for observed in ("invented", "tool output", None):
            with self.subTest(observed=observed):
                entry["observed"] = observed
                self.output.write_text(json.dumps(self.report))
                target = self.directory / f"{observed}.html"

                result = self.run_trace("render", self.output, target)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())

    def test_move_within_hunk(self):
        """Regeneration - A second addition is a different target"""
        code = (
            b"def count(order):\n"
            b"    parcels = order.parcels\n"
            b"    return len(parcels)\n"
        )
        self.data["head"] = self.snapshot(code, self.base)
        self.selected["revision"] = self.data["head"]
        report = self.accepted()
        change = report["changes"][0]
        self.assertIn("+    return len(parcels)", change["diff"])

        change["line"] = 3
        self.output.write_text(json.dumps(report))
        target = self.directory / "moved.html"
        result = self.run_trace("render", self.output, target)
        self.assertIn("diff fingerprint mismatch", result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())

    def test_invented_times(self):
        """Gaps - Reject invented times in cases and reports"""
        entry = self.entries[0]
        entry.update(text="", focus="")
        for disclosure in ("withheld", "unavailable"):
            entry["disclosure"] = disclosure
            if disclosure == "unavailable":
                entry["line"] = None
                del entry["record_sha256"]

            with self.subTest(disclosure=disclosure, action="select"):
                self.output = self.directory / f"{disclosure}.json"
                entry["timestamp"] = "2026-03-01T10:00:00Z"
                self.rejected()

            with self.subTest(disclosure=disclosure, action="render"):
                self.output = self.directory / f"{disclosure}-ok.json"
                del entry["timestamp"]
                report = self.accepted()
                record = report["observations"][0]
                self.assertIsNone(record["timestamp"])
                valid = self.directory / f"{disclosure}-ok.html"
                result = self.run_trace("render", self.output, valid)
                self.assertEqual(result.returncode, 0, result.stderr)

                record["timestamp"] = "2026-03-01T10:00:00Z"
                self.output.write_text(json.dumps(report))
                target = self.directory / f"{disclosure}.html"
                result = self.run_trace("render", self.output, target)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())
