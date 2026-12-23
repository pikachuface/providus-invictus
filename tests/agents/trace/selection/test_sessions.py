import json
from stat import S_IMODE

from tests.agents.trace.fixtures.activity import ActivityTrial, tokens
from tests.agents.trace.fixtures.trial import EXCLUDED, Trial, message


class SessionTests(Trial):
    def test_selected_report(self):
        """Trace - Retain only the reviewed text and Git hunk"""
        self.assertEqual(self.accepted(), self.report)
        self.assertEqual(S_IMODE(self.output.stat().st_mode), 0o600)

    def test_appended_activity(self):
        """Boundary - Ignore later work mentioning the same subject"""
        self.accepted()
        first = self.output.read_bytes()

        with self.source.open("ab") as stream:
            stream.write(message("Count all parcels. " + EXCLUDED))
        self.output = self.directory / "second.json"
        self.accepted()
        self.assertEqual(first, self.output.read_bytes())

    def test_changed_record(self):
        """Boundary - Detect even a change outside the passage"""
        original = self.source.read_bytes()
        updated = original.replace(b"parcels." + EXCLUDED.encode(),
                                   b"parcels. changed")
        self.assertNotEqual(original, updated)
        self.source.write_bytes(updated)

        self.rejected()

    def test_malformed_record(self):
        """Disclosure - Suppress decoder details and paths"""
        valid = message(self.entries[0]["text"])
        cases = {
            "plaintext": EXCLUDED.encode(),
            "duplicate": valid[:-1] + b',"type":"response_item"}',
            "nan": valid[:-1] + b',"extraNumber":NaN}',
            "encoding": b"\xff",
        }
        for issue, raw in cases.items():
            with self.subTest(issue=issue):
                self.output = self.directory / f"{issue}.json"
                self.replace_record(self.entries[0], raw)
                self.rejected()

    def test_tool_passages(self):
        """Disclosure - Keep excerpts of edits and command output"""
        edits = ("apply_patch", "exec")
        for tool in edits:
            with self.subTest(tool=tool):
                self.output = self.directory / f"{tool}.json"
                edit, _, check = self.entries
                edit["kind"] = "edit request"
                check["kind"] = "observed output"
                deltas = [
                    (edit, {
                        "type": "custom_tool_call",
                        "name": tool,
                        "input": EXCLUDED + edit["text"],
                    }),
                    (check, {
                        "type": "function_call_output",
                        "output": check["text"] + EXCLUDED,
                    }),
                ]
                for entry, payload in deltas:
                    entry.pop("timestamp", None)
                    record = {
                        "type": "response_item",
                        "payload": payload,
                    }
                    raw = json.dumps(record).encode()
                    self.replace_record(entry, raw)

                edit, _, check = self.accepted()["observations"]
                self.assertEqual(edit["observed"], f"{tool} input")
                self.assertEqual(check["observed"], "tool output")
                self.assertEqual(edit["text"], "Count all parcels.")
                self.assertEqual(check["text"],
                                 "Parcel count looks correct.")

    def test_hidden_content(self):
        """Disclosure - Reject internal and unrelated fields"""
        entry = self.entries[0]
        entry["text"] = EXCLUDED
        entry["focus"] = ""
        for role in ("system", "developer", "assistant"):
            with self.subTest(role=role):
                record = json.loads(message(EXCLUDED))
                payload = record["payload"]
                payload["role"] = role
                if role == "assistant":
                    payload["channel"] = "analysis"
                raw = json.dumps(record).encode()
                self.replace_record(entry, raw)
                self.rejected()

    def test_approval_and_passage(self):
        """Disclosure - Reject unreviewed and misleading selections"""
        entry = self.entries[0]
        for field, value in [
            ("text", "Invented request."),
            ("focus", EXCLUDED),
            ("disclosure", "complete"),
            ("disclosure", "withheld"),
            ("record_sha256", "0" * 64),
            ("line", 100),
            ("extra", EXCLUDED),
            ("observed", "tool output"),
        ]:
            with self.subTest(field=field):
                original = entry.copy()
                entry[field] = value
                self.rejected()
                self.entries[0] = entry = original

        self.data["reviewed"] = 1
        self.rejected()

    def test_received_message(self):
        """Receipt - Keep the text without inferring authorship"""
        entry = self.entries[0]
        record = json.loads(message(entry["text"]))
        payload = record["payload"]
        payload.update(role="user", content=[
            {"type": "input_text", "text": EXCLUDED},
            {"type": "input_text", "text": entry["text"]},
        ])
        self.replace_record(entry, json.dumps(record).encode())
        entry.update(kind="message received", disclosure="redacted")

        received = self.accepted()["observations"][0]
        self.assertEqual(received["kind"], "message received")
        self.assertEqual(received["text"], entry["text"])

    def test_missing_and_withheld(self):
        """Gaps - Keep session mapping even without source content"""
        entry, _, check = self.entries
        entry.update(disclosure="unavailable", line=None,
                     text="", focus="", timestamp=None)
        del entry["record_sha256"]
        check.update(disclosure="withheld", text="")

        report = self.accepted()
        self.assertEqual(report["sessions"], self.report["sessions"])
        for index in (0, 2):
            observation = report["observations"][index]
            self.assertIsNone(observation["observed"])
            self.assertIsNone(observation["text_sha256"])
            self.assertEqual(observation["text"], "")

    def test_copies(self):
        """Origins - Three copies still support only one request"""
        entry = self.entries[0]
        for number in (3, 5):
            copy = dict(entry, line=number, id=f"copy-{number}",
                        provenance="mirrored")
            self.entries.append(copy)
            self.replace_record(copy, message(entry["text"]))

        report = self.accepted()
        origins = {item["origin"] for item in report["observations"]}
        self.assertEqual(origins, {"request", "advice", "check"})
        self.assertEqual(report["changes"], self.report["changes"])

    def test_whole_command(self):
        """Disclosure - An excerpt must not copy a whole command"""
        entry = self.entries[0]
        record = {
            "type": "response_item",
            "payload": {
                "type": "custom_tool_call",
                "name": "exec",
                "input": entry["text"],
            },
        }
        del entry["timestamp"]
        self.replace_record(entry, json.dumps(record).encode())

        self.rejected()

    def test_partial_message(self):
        """Disclosure - A mixed message needs an excerpt label"""
        entry = self.entries[1]
        record = json.loads(message(entry["text"]))
        record["timestamp"] = entry["timestamp"]
        record["payload"]["content"].append({"type": "image"})
        self.replace_record(entry, json.dumps(record).encode())

        self.rejected()

    def test_visibility(self):
        """Disclosure - Reject hidden and contradictory messages"""
        entry = self.entries[0]
        entry.update(text=EXCLUDED, focus="")
        for number, flags in enumerate([
            {"is_meta": True},
            {"is_meta": True, "visible": True},
            {"is_meta": False, "hidden": True},
            {"is_meta": "false"},
            {"visibility": "internal"},
            {"metadata": {"is_meta": True}},
        ]):
            with self.subTest(flags=flags):
                self.output = self.directory / f"{number}.json"
                record = json.loads(message(EXCLUDED))
                record["payload"].update(
                    role="user",
                    content=[dict(type="input_text", text=EXCLUDED)],
                    **flags,
                )
                raw = json.dumps(record).encode()
                self.replace_record(entry, raw)

                self.rejected()
                target = self.directory / "report.html"
                result = self.run_trace("render", self.output, target)
                self.assertNotIn(EXCLUDED, result.stderr)
                self.assertFalse(target.exists())

    def test_case_description(self):
        """Classification - Keep the observation independent"""
        entry = self.entries[0]
        entry["kind"] = "Observed tool output"
        record = json.loads(message(entry["text"]))
        payload = record["payload"]
        payload["role"] = "user"
        payload["content"][0]["type"] = "input_text"
        self.replace_record(entry, json.dumps(record).encode())

        retained = self.accepted()["observations"][0]
        self.assertEqual(retained.get("observed"), "user message")
        self.assertEqual(retained["kind"], "Observed tool output")

    def test_thread_conflict(self):
        """Identity - Reject contradictory mappings via symlinks"""
        # Both selected lines and fingerprints match the same file.
        lines = self.source.read_bytes().splitlines()
        lines[3] = self.lead.read_bytes().splitlines()[3]
        self.source.write_bytes(b"\n".join(lines) + b"\n")
        alternate = self.directory / "alternate"
        alternate.symlink_to(self.source)
        self.data["sessions"][0]["source"] = str(alternate)

        self.rejected()

    def test_record_thread(self):
        """Identity - Compare thread metadata on selected lines"""
        entry = self.entries[0]
        record = json.loads(message(entry["text"]))
        record["thread_id"] = "another-thread"
        self.replace_record(entry, json.dumps(record).encode())

        self.rejected()

    def test_conflicting_role(self):
        """Classification - Reject mixed structural roles"""
        entry = self.entries[0]
        record = json.loads(message(entry["text"]))
        payload = record["payload"]
        payload["content"].append(dict(type="input_text", text="x"))
        self.replace_record(entry, json.dumps(record).encode())

        self.rejected()

    def test_unselected_metadata(self):
        """Identity - Only the selected record supplies metadata"""
        lines = self.source.read_bytes().splitlines()
        lines[0] = json.dumps({
            "type": "session_meta",
            "payload": {"id": EXCLUDED},
        }).encode()
        # A later selected line still has to work after invalid bytes.
        lines[2] = b"\xff"
        self.source.write_bytes(b"\r\n".join(lines))

        self.assertEqual(self.accepted(), self.report)


class NativeMeasurementTests(ActivityTrial):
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
