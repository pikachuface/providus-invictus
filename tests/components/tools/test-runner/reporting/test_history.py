import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from discovery.inputs import changes, fingerprint
from reporting.history import begin, finish
from reporting.markdown_report import render_markdown
from results.result_tree import ResultItem, build_tree

HISTORY = Path(".local/test-results")
REPORT = Path(".cache/test-runner/overview.md")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temporary.name)

        self.test = Path("tests/scenarios/tools/lab/test_guest.py")
        self.test.parent.mkdir(parents=True)
        self.test.write_bytes(b"first")
        self.target = SimpleNamespace(
            path=self.test,
            case="Guest.test_shutdown",
            inputs=(self.test,),
            memory_mib=512,
            storage_mib=64,
            guest_disk_mib=0,
        )
        result = ResultItem(self.test.name, "PASS")
        self.tree = build_tree({self.test: result})
        REPORT.parent.mkdir(parents=True)
        REPORT.write_bytes(b"existing report")

    def test_only_finish_publishes_all_three_private_files(self):
        run = begin([self.target], "first")
        lock = run.directory / "inputs.lock"
        saved = lock.read_bytes()
        self.assertFalse((HISTORY / "first").exists())
        self.assertEqual((), run.notices)

        directory = finish(run, self.tree, outcome="PASS")

        self.assertEqual(HISTORY / "first", directory)
        self.assertEqual(0o700, directory.stat().st_mode & 0o777)
        files = {path.name for path in directory.iterdir()}
        expected = {"inputs.lock", "results.json", "overview.md"}
        self.assertEqual(expected, files)
        for path in directory.iterdir():
            self.assertEqual(0o600, path.stat().st_mode & 0o777)

        published = (directory / "inputs.lock").read_bytes()
        self.assertEqual(saved, published)
        report = (directory / "overview.md").read_text()
        self.assertEqual(render_markdown(self.tree), report)
        data = json.loads((directory / "results.json").read_bytes())
        self.assertEqual("first", data["run_id"])
        self.assertEqual("PASS", data["outcome"])
        self.assertEqual("tests/", data["tree"]["label"])
        self.assertEqual(
            [
                {
                    "path": str(self.test),
                    "case": "Guest.test_shutdown",
                    "memory_mib": 512,
                    "storage_mib": 64,
                },
            ],
            data["planned"],
        )
        self.assertFalse(run.directory.exists())
        self.assertEqual(b"existing report", REPORT.read_bytes())

    def test_failed_checks_keep_their_details(self):
        run = begin([self.target], "failed")
        check = ResultItem("Save", "FAIL", ["Expected <two>"])
        tree = ResultItem("tests/", children=[check])

        directory = finish(run, tree, outcome="FAIL")

        data = json.loads((directory / "results.json").read_bytes())
        self.assertEqual("FAIL", data["outcome"])
        child = data["tree"]["children"][0]
        self.assertEqual(["Expected <two>"], child["messages"])
        text = (directory / "overview.md").read_text()
        self.assertEqual(render_markdown(tree), text)

    def test_incomplete_run_keeps_decisions_and_drift(self):
        run = begin([self.target], "partial")
        self.test.write_bytes(b"second")
        after = fingerprint([self.target], allow_missing=True)
        drift = changes(run.before, after)
        skip = "SKIPPED BY USER - NOT ENOUGH RAM (512 MiB > 256 MiB)"

        directory = finish(
            run,
            self.tree,
            outcome="INCOMPLETE",
            user_skips=[skip],
            input_changes=drift,
        )

        data = json.loads((directory / "results.json").read_bytes())
        self.assertEqual("INCOMPLETE", data["outcome"])
        self.assertEqual([skip], data["user_skips"])
        expected = [f"CHANGED {self.test}"]
        self.assertEqual(expected, data["input_changes"])
        text = (directory / "overview.md").read_text()
        self.assertIn("INCOMPLETE", text)
        self.assertIn("SKIPPED BY USER", text)
        self.assertIn("CHANGED", text)
        self.assertEqual([], self.tree.messages)

    def test_only_previous_matching_selection_provides_notices(self):
        first = begin([self.target], "zzz")
        finish(first, self.tree, outcome="PASS")
        self.test.write_bytes(b"second")
        newer = begin([self.target], "aaa")
        self.assertEqual((f"CHANGED {self.test}",), newer.notices)
        finish(newer, self.tree, outcome="PASS")

        case = self.target.case
        self.target.case = "Guest.test_boot"
        self.test.write_bytes(b"third")
        other = begin([self.target], "different")
        self.assertEqual((), other.notices)
        finish(other, self.tree, outcome="PASS")

        self.target.case = case
        self.test.write_bytes(b"second")
        current = begin([self.target], "current")
        self.assertEqual((), current.notices)
        self.assertEqual("aaa", current.previous_id)
        self.assertTrue((current.directory / "inputs.lock").exists())

    def test_missing_or_stale_history_cannot_supply_a_baseline(self):
        original = begin([self.target], "original")
        finish(original, self.tree, outcome="PASS")
        self.test.write_bytes(b"changed")
        for name in ("missing", "stale", "broken", "linked"):
            current = begin([self.target], name)
            directory = finish(current, self.tree, outcome="PASS")
            lock = directory / "inputs.lock"
            if name == "missing":
                lock.unlink()
            if name == "stale":
                lock.write_bytes(b"{}")
            if name == "broken":
                (directory / "results.json").write_bytes(b"bad")
            if name == "linked":
                lock.unlink()
                lock.symlink_to(HISTORY.absolute() / "missing")

        run = begin([self.target], "now")

        self.assertEqual("original", run.previous_id)
        self.assertEqual((f"CHANGED {self.test}",), run.notices)

    def test_lost_staging_evidence_stops_publication(self):
        for name in ("missing", "stale"):
            run = begin([self.target], name)
            lock = run.directory / "inputs.lock"
            if name == "missing":
                lock.unlink()
            else:
                lock.write_bytes(b"{}")

            with self.assertRaises((ValueError, OSError)):
                finish(run, self.tree, outcome="PASS")

            self.assertFalse((HISTORY / name).exists())

    def test_history_never_replaces_an_existing_directory(self):
        run = begin([self.target], "occupied")
        directory = HISTORY / "occupied"
        directory.mkdir(parents=True)

        with self.assertRaises(FileExistsError):
            finish(run, self.tree, outcome="PASS")

        self.assertEqual([], list(directory.iterdir()))
        self.assertTrue((run.directory / "inputs.lock").exists())

    def test_publish_renames_only_inside_destination_filesystem(self):
        run = begin([self.target], "interrupted")
        final = HISTORY / "interrupted"

        def interrupt(source, destination):
            root = HISTORY.resolve()
            self.assertTrue(source.resolve().is_relative_to(root))
            self.assertEqual(final, destination)
            self.assertFalse(final.exists())
            self.assertEqual(
                {"inputs.lock", "results.json", "overview.md"},
                {p.name for p in source.iterdir()},
            )
            raise OSError("interrupted publication")

        with patch.object(Path, "rename", interrupt):
            with self.assertRaisesRegex(OSError, "interrupted"):
                finish(run, self.tree, outcome="PASS")

        self.assertEqual([], list(HISTORY.iterdir()))
        self.assertTrue((run.directory / "inputs.lock").exists())
        self.assertEqual(b"existing report", REPORT.read_bytes())

    def test_linked_history_root_cannot_redirect_results(self):
        run = begin([self.target], "redirect")
        Path("other").mkdir()
        Path(".local").symlink_to("other")

        with self.assertRaises((ValueError, OSError)):
            finish(run, self.tree, outcome="PASS")

        self.assertEqual([], list(Path("other").iterdir()))

    def test_pass_requires_final_results_without_skips_or_drift(self):
        run = begin([self.target], "pending")
        for outcome, tree, details in (
            ("RUNNING", self.tree, {}),
            ("PASS", ResultItem("tests/", "ERROR"), {}),
            ("PASS", self.tree, {"user_skips": ["low RAM"]}),
            ("PASS", self.tree, {"input_changes": ["new file"]}),
        ):
            with self.subTest(outcome=outcome, details=details):
                with self.assertRaises(ValueError):
                    finish(run, tree, outcome=outcome, **details)
                self.assertFalse((HISTORY / "pending").exists())

    def test_completed_id_is_rejected_before_dispatch(self):
        run = begin([self.target], "first")
        finish(run, self.tree, outcome="PASS")

        with self.assertRaises(FileExistsError):
            begin([self.target], "first")
        self.assertFalse(run.directory.exists())

    def test_default_recheck_catches_lost_inputs(self):
        run = begin([self.target], "disappeared")
        self.test.unlink()

        with self.assertRaises(ValueError):
            finish(run, self.tree, outcome="PASS")
        self.assertFalse((HISTORY / "disappeared").exists())

        directory = finish(run, self.tree, outcome="INCOMPLETE")
        data = json.loads((directory / "results.json").read_bytes())
        expected = [f"MISSING {self.test}"]
        self.assertEqual(expected, data["input_changes"])

    def test_comparison_ignores_order_but_requires_every_case(self):
        extra = SimpleNamespace(
            path=self.test,
            case="Guest.test_boot",
            inputs=(self.test,),
            memory_mib=512,
            storage_mib=64,
            guest_disk_mib=0,
        )
        both = begin([extra, self.target], "both")
        finish(both, self.tree, outcome="PASS")

        single = begin([self.target], "one")
        self.assertIsNone(single.previous_id)
        finish(single, self.tree, outcome="PASS")

        again = begin([self.target, extra], "reversed")
        self.assertEqual("both", again.previous_id)
        self.assertEqual((), again.notices)

    def test_incomplete_run_keeps_the_completed_baseline(self):
        first = begin([self.target], "first")
        finish(first, self.tree, outcome="PASS")

        self.test.write_bytes(b"second")
        partial = begin([self.target], "partial")
        finish(
            partial,
            self.tree,
            outcome="INCOMPLETE",
            user_skips=["SKIPPED BY USER - NOT ENOUGH RAM"],
        )

        again = begin([self.target], "again")
        self.assertEqual("first", again.previous_id)
        self.assertEqual((f"CHANGED {self.test}",), again.notices)

    def test_corrupt_metadata_falls_back_to_matching_evidence(self):
        first = begin([self.target], "original")
        finish(first, self.tree, outcome="PASS")

        for key in ("tree", "planned", "user_skips"):
            with self.subTest(key=key):
                if key == "planned":
                    self.target.case = "Guest.test_other"
                other = begin([self.target], "damaged-" + key)
                folder = finish(other, self.tree, outcome="PASS")
                metadata = folder / "results.json"
                data = json.loads(metadata.read_bytes())
                if key == "planned":
                    data["planned"] = first.planned
                else:
                    del data[key]
                metadata.write_text(json.dumps(data))

                self.target.case = "Guest.test_shutdown"
                current = begin([self.target], "check-" + key)
                self.assertEqual("original", current.previous_id)
                self.assertEqual((), current.notices)

    def test_baseline_requires_the_test_in_inventory_and_tree(self):
        first = begin([self.target], "first")
        finish(first, self.tree, outcome="PASS")

        missing = begin([self.target], "no-source", before={})
        finish(missing, self.tree, outcome="PASS", input_changes=())
        current = begin([self.target], "check-source")
        self.assertEqual("first", current.previous_id)

        other = self.test.with_name("test_other.py")
        wrong = build_tree({other: ResultItem(other.name, "PASS")})
        unrelated = begin([self.target], "wrong-tree")
        finish(unrelated, wrong, outcome="PASS")
        current = begin([self.target], "check-tree")
        self.assertEqual("first", current.previous_id)
