import json
from pathlib import Path

from tests.agents.trace.fixtures.activity import ActivityTrial
from tests.agents.trace.fixtures.trial import EXCLUDED


EXAMPLE = Path(__file__).parents[1] / "fixtures" / "activity.json"


class ActivityTests(ActivityTrial):
    def test_round_trip(self):
        """Activity - Render all selected evidence without sources"""
        report = self.accepted()
        self.assertEqual(report, json.loads(EXAMPLE.read_bytes()))

        self.source.rename(self.directory / "offline-source")
        self.lead.rename(self.directory / "offline-lead")
        self.environment["PATH"] = str(self.directory)
        target = self.directory / "report.html"
        result = self.run_trace("render", self.output, target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(EXCLUDED, target.read_text())

    def test_bad_annotations(self):
        """Activity - Reject conflicting labels and unselected data"""
        check = self.output_record["check"]
        for item, field, value in [
            (check, "count", True),
            (check, "count", -1),
            (check, "type", "claim"),
            (self.review["check"], "type", "output"),
            (self.review["order"], "after", "unknown"),
            (self.brief, "instruction", "sent"),
            (self.brief["convention"], "passage", "Rule:"),
            (self.brief["convention"], "passage", "count(order)"),
            (self.brief["convention"], "path", "../shipping.py"),
            (self.sample["usage"], "counted", 200),
            (self.sample["usage"], "previous", "unknown"),
            (self.sample, "text", EXCLUDED),
            (self.context, "turn", {"model": EXCLUDED}),
        ]:
            with self.subTest(field=field):
                original = item.copy()
                item[field] = value
                self.rejected()
                item.clear()
                item.update(original)

    def test_replay(self):
        """Activity - Replayed position leaves event order open"""
        output = self.entries[-1]
        output["provenance"] = "reconstructed"
        self.entries.insert(0, self.entries.pop())

        first = self.accepted()["observations"][0]
        self.assertEqual(first["provenance"], "reconstructed")
        self.assertNotIn("order", first)

    def test_order_cycle(self):
        """Activity - A copy cannot establish circular ordering"""
        self.entries[0]["order"] = {
            "after": "check",
            "basis": "Conflicting reference",
        }
        self.rejected()

    def test_cycle_via_copies(self):
        """Order - Copies cannot conceal contradictory directions"""
        request = self.entries[0]
        self.entries.extend([
            dict(request, id="request-copy"),
            dict(self.review, id="check-copy"),
        ])
        self.entries[-1].pop("order")
        request["order"] = dict(after="check-copy", basis="Copy")
        self.review["order"]["after"] = "request-copy"

        self.rejected()

    def test_other_sources(self):
        """Activity - Qualify reconstruction, claims and reruns"""
        self.brief.update(
            provenance="reconstructed", instruction="reconstruction"
        )
        self.review["check"].update(type="claim", count=2)
        self.output_record["check"]["type"] = "rerun"
        self.entries[1].update(
            line=None,
            disclosure="unavailable",
            text="",
            timestamp=None,
        )
        del self.entries[1]["record_sha256"]

        records = self.accepted()["observations"]
        by_id = {entry["id"]: entry for entry in records}
        self.assertEqual(by_id["advice"]["disclosure"], "unavailable")
        instruction = by_id["brief"]["instruction"]
        self.assertEqual(instruction, "reconstruction")
        self.assertEqual(by_id["check"]["check"]["type"], "claim")
        self.assertEqual(by_id["run"]["check"]["type"], "rerun")

    def test_hidden_reconstruction(self):
        """Instructions - Keep withheld reconstructions explicit"""
        sent = self.entries[1]
        sent.update(
            provenance="reconstructed",
            disclosure="withheld",
            timestamp=None,
            text="",
        )
        self.rejected()

        sent["instruction"] = "reconstruction"
        retained = self.accepted()["observations"][1]
        self.assertEqual(retained["instruction"], "reconstruction")

    def test_metadata_order(self):
        """Agents - Reject order annotations outside activity"""
        for entry in (self.context, self.sample):
            with self.subTest(key=entry["id"]):
                self.output = self.directory / entry["id"]
                entry["order"] = dict(after="request", basis="Reply")
                self.rejected()
                del entry["order"]

    def test_metadata_link(self):
        """Changes - Only link observations with source dialogs"""
        link = self.selected["links"][0]
        for key in ("sample", "context"):
            with self.subTest(key=key):
                self.output = self.directory / f"{key}.json"
                link["observation"] = key
                self.rejected()
