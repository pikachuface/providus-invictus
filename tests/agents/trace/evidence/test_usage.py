import json

from tests.agents.trace.fixtures.activity import ActivityTrial, tokens


class UsageTests(ActivityTrial):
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

    def test_usage_cycle(self):
        """Usage - Require the baseline to precede the sample"""
        self.baseline["usage"]["previous"] = "sample"

        self.rejected()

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
