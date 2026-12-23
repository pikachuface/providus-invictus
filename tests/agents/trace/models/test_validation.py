import json

from tests.agents.trace.fixtures.trial import EXCLUDED, Trial, message


class ValidationTests(Trial):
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

    def test_broken_relationships(self):
        """Origins - Reject misleading or unresolved references"""
        link = self.selected["links"][0]
        session = self.data["sessions"][0]
        for item, key, value in [
            (session, "parent", "review"),
            (self.entries[0], "origin", "missing"),
            (link, "reviewer", ""),
            (link, "observation", "missing"),
            (link, "relationship", "assumed"),
        ]:
            with self.subTest(key=key):
                original = item[key]
                item[key] = value
                self.rejected()
                item[key] = original

        self.selected["links"].append(link)
        self.rejected()

    def test_focus(self):
        """Focus - Overlapping matches are ambiguous"""
        entry = self.entries[0]
        entry.update(text="aaa", focus="aa")
        self.replace_record(entry, message("aaa"))

        self.rejected()
