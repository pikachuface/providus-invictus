import json

from tests.agents.trace.fixtures.trial import EXCLUDED, Trial, message


class SessionTests(Trial):
    def test_appended_activity(self):
        """Boundary - Ignore later work mentioning the same subject"""
        self.accepted()
        first = self.output.read_bytes()

        with self.source.open("ab") as stream:
            stream.write(message("Count all parcels. " + EXCLUDED))
        self.output = self.directory / "second.json"
        self.accepted()
        self.assertEqual(first, self.output.read_bytes())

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
