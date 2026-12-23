from stat import S_IMODE

from tests.agents.trace.fixtures.activity import ActivityTrial
from tests.agents.trace.fixtures.trial import Trial


class SessionTests(Trial):
    def test_selected_report(self):
        """Trace - Retain only the reviewed text and Git hunk"""
        self.assertEqual(self.accepted(), self.report)
        self.assertEqual(S_IMODE(self.output.stat().st_mode), 0o600)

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


class ConventionTests(ActivityTrial):
    def test_pinned_passage(self):
        """Conventions - Report the first error at its source"""
        # Only the base contains the passage. A later record also
        # fails so deferring the Git check would hide this error.
        self.brief["convention"]["revision"] = self.head
        self.sample["record_sha256"] = "0" * 64
        detail = "Convention passage missing from the pinned file."

        for disclosure in (
            "excerpt",
            "withheld",
            "unavailable",
        ):
            with self.subTest(disclosure=disclosure):
                self.brief["disclosure"] = disclosure
                location = "JSONL line 4. "
                if disclosure == "unavailable":
                    self.brief["line"] = None
                    del self.brief["record_sha256"]
                    location = ""

                result = self.select()
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr,
                    f"Trace failed. {location}{detail}\n",
                )
                self.assertFalse(self.output.exists())
