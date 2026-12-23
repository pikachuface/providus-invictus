import json
from pathlib import Path

from tests.agents.trace.fixture import EXCLUDED, Trial


EXAMPLE = Path(__file__).with_name("activity.json")


class ActivityTests(Trial):
    def setUp(self):
        super().setUp()
        session = self.data["sessions"][1]
        session["requested"] = {
            "model": None,
            "effort": "high",
            "basis": "Selected assignment",
        }
        session["configured"] = {
            "model": "example",
            "effort": "medium",
            "basis": "Reviewed snapshot",
        }

        request, sent, review = self.entries
        self.review = review
        sent["instruction"] = "sent"
        review["order"] = {
            "after": request["id"],
            "basis": "The recheck explicitly quotes the request.",
        }
        review["check"] = {
            "type": "review",
            "revision": self.head,
            "command": None,
            "tests": None,
            "count": None,
            "result": "Accepted the counting rule.",
            "gaps": "Static review only.",
        }
        self.baseline = self.add_record(
            "baseline", 1, tokens(100, 10), usage={
                "previous": None,
                "basis": "No earlier coverage.",
            }
        )
        self.context = self.add_record("context", 3, {
            "type": "turn_context",
            "payload": {
                "model": "example",
                "effort": "high",
                "cwd": EXCLUDED,
            },
        }, turn=True)

        self.brief = self.add_record("brief", 4, {
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [{
                    "type": "input_text",
                    "text": "Rule: return 1. Check the count.",
                }],
            },
        }, instruction="historical brief")
        self.brief.update(text="Rule: return 1.", focus="return 1")
        self.brief["convention"] = {
            "revision": self.base,
            "path": "shipping.py",
            "passage": "return 1",
        }
        task = dict(
            self.brief,
            id="task",
            instruction="received",
            text="Check the count.",
            focus="",
        )
        del task["convention"]
        self.entries.append(task)
        self.sample = self.add_record(
            "sample", 5, tokens(120, 20), usage={
                "previous": "baseline",
                "basis": "Verified original thread and interval.",
            }
        )
        output = self.add_record("run", 6, {
            "type": "response_item",
            "payload": {
                "type": "function_call_output",
                "output": EXCLUDED + "Selected 0 tests.",
            },
        }, check={
            "type": "output",
            "revision": "Working tree after the edit",
            "command": "run tests",
            "tests": "parcel count",
            "count": 0,
            "result": "Exited successfully.",
            "gaps": "No test coverage.",
        })
        output["text"] = "Selected 0 tests."
        self.output_record = output

    def add_record(self, key, line, record, **annotations):
        entry = dict(
            id=key,
            origin=key,
            session="review",
            line=line,
            kind=key,
            provenance="original",
            disclosure="excerpt",
            text="",
            focus="",
            **annotations,
        )
        self.entries.append(entry)
        self.replace_record(entry, json.dumps(record).encode())
        return entry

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

    def test_accounting(self):
        """Usage - Require two compatible original samples"""
        report = self.accepted()
        samples = {
            item["id"]: item["usage"]["counted"]
            for item in report["observations"] if "usage" in item
        }
        self.assertEqual(samples, {"baseline": None, "sample": 20})

        with self.source.open("ab") as stream:
            stream.write(json.dumps(tokens(170, 50)).encode())
        self.output = self.directory / "second.json"
        self.assertEqual(self.accepted(), report)

    def test_exclusions(self):
        """Usage - Exclude synthetic, reset and ambiguous intervals"""
        cases = {
            "zero": tokens(0, 20),
            "reset": tokens(30, 20),
            "duplicate total": tokens(100, 20),
            "excluded span": tokens(180, 20),
            "missing last": tokens(120, None),
            "synthetic": dict(tokens(120, 20), synthetic=True),
            "reconstructed": tokens(120, 20),
            "unreviewed": tokens(120, 20),
        }
        for issue, record in cases.items():
            with self.subTest(issue=issue):
                self.output = self.directory / f"{issue}.json"
                if issue == "reconstructed":
                    self.sample["provenance"] = "reconstructed"
                if issue == "unreviewed":
                    self.sample["provenance"] = "original"
                    self.sample["usage"]["previous"] = None
                raw = json.dumps(record).encode()
                self.replace_record(self.sample, raw)

                report = self.accepted()
                measured = report["observations"][-2]["usage"]
                self.assertIsNone(measured["counted"])

    def test_repeated_after_reset(self):
        """Usage - A reset cannot make a repeat count twice"""
        self.entries.pop()
        self.add_record("reset", 6, tokens(100, 10), usage={
            "previous": "sample",
            "basis": "Unexplained reset",
        })
        self.add_record("repeat", 7, tokens(120, 20), usage={
            "previous": "reset",
            "basis": "Repeated values",
        })

        records = self.accepted()["observations"]
        self.assertIsNone(records[-2]["usage"]["counted"])
        self.assertIsNone(records[-1]["usage"]["counted"])

    def test_bad_baseline(self):
        """Usage - An incomplete sample cannot start an interval"""
        baseline = self.baseline
        raw = json.dumps(tokens(100, None)).encode()
        self.replace_record(baseline, raw)

        report = self.accepted()
        measured = report["observations"][-2]["usage"]
        self.assertIsNone(measured["counted"])

    def test_copy(self):
        """Usage - Count the original once regardless of view order"""
        copy = dict(self.sample, id="copy", provenance="mirrored")
        self.entries.insert(0, copy)
        self.entries.reverse()

        report = self.accepted()
        counted = {
            entry["id"]: entry["usage"]["counted"]
            for entry in report["observations"] if "usage" in entry
        }
        self.assertEqual(counted, {
            "sample": 20,
            "copy": None,
            "baseline": None,
        })

    def test_ambiguous_thread(self):
        """Usage - Two sources have no shared line numbering"""
        lead, review = self.data["sessions"]
        lead["thread"] = review["thread"]
        other = dict(self.baseline, id="other", origin="other",
                     session="lead")
        raw = json.dumps(tokens(90, 10)).encode()
        self.replace_record(other, raw)
        self.entries.insert(0, other)
        self.entries.append(dict(self.sample, id="copy",
                                 provenance="mirrored"))

        results = []
        for name in ("forward", "reverse"):
            self.output = self.directory / f"{name}.json"
            records = self.accepted()["observations"]
            results.append({
                item["id"]: item["usage"]
                for item in records if "usage" in item
            })
            self.entries.reverse()

        self.assertEqual(results[0], results[1])
        for sample in results[0].values():
            self.assertIsNone(sample["counted"])
        self.assertIn("aliases", results[0]["sample"]["reason"])
        self.assertIn("Copy", results[0]["copy"]["reason"])

    def test_different_thread(self):
        """Usage - A parent's measurement cannot start a child run"""
        baseline = self.baseline
        baseline["session"] = "lead"
        raw = json.dumps(tokens(100, 10)).encode()
        self.replace_record(baseline, raw)

        report = self.accepted()
        measured = report["observations"][-2]["usage"]
        self.assertIsNone(measured["counted"])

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

    def test_usage_cycle(self):
        """Usage - Require the baseline to precede the sample"""
        self.baseline["usage"]["previous"] = "sample"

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

    def test_nested_measurements(self):
        """Usage - Apply disclosure and origin to nested counters"""
        for key in ("info", "total_token_usage", "last_token_usage"):
            for flag in ("hidden", "synthetic", "metadata"):
                with self.subTest(key=key, flag=flag):
                    name = f"{key}-{flag}.json"
                    self.output = self.directory / name
                    record = tokens(120, 20)
                    info = record["payload"]["info"]
                    counter = info if key == "info" else info[key]
                    if flag == "metadata":
                        counter[flag] = {"is_synthetic": True}
                    else:
                        counter[flag] = True
                    raw = json.dumps(record).encode()
                    self.replace_record(self.sample, raw)

                    if flag == "hidden":
                        self.rejected()
                        continue

                    observations = self.accepted()["observations"]
                    usage = observations[-2]["usage"]
                    self.assertIsNone(usage["counted"])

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

    def test_retained_usage(self):
        """Regeneration - Recheck retained accounting offline"""
        report = self.accepted()
        report["observations"][-2]["usage"]["counted"] = 120
        self.output.write_text(json.dumps(report))
        target = self.directory / "changed.html"

        result = self.run_trace("render", self.output, target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("measurement", result.stderr)
        self.assertFalse(target.exists())


def tokens(total, last):
    return {
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": total},
                "last_token_usage": {"total_tokens": last},
                "extra": EXCLUDED,
            },
        },
    }
