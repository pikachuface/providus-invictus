import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from discovery.inputs import changes, fingerprint, stage
from discovery.manifests import plan
from discovery.selection import Selection


class InputTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temporary.name)

        suite = Path("tests/components/tools/agents/trace")
        self.test = suite / "models/test_activity.py"
        self.manifest = self.test.parent / "manifest.json"
        self.fixture = suite / "fixtures/activity.json"
        self.helper = suite / "views/documents/page.py"
        self.source = Path("tools/agents/trace/models/activity.py")
        self.extra = Path("documents/sample.md")
        self.runner = Path("tools/test-runner/execution/project.py")
        self.files = {
            self.test,
            self.manifest,
            self.fixture,
            self.helper,
            self.source,
            self.extra,
            self.runner,
            Path("bin/run-tests"),
            Path("tests/run-tests.sh"),
            Path("tests/components/__init__.py"),
            suite / "fixtures/log.txt",
        }
        for path in self.files:
            self.create(path)

        self.target = SimpleNamespace(
            path=self.test,
            case=None,
            inputs=(self.test, self.manifest, self.extra),
        )

    def create(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"abc")

    def test_inventory_covers_only_the_selected_tools(self):
        for other in (
            "tools/agents/docs/compile.py",
            "tests/scenarios/tools/lab/lifetime.py",
            "tools/agents/trace/.cache/output",
            "tools/agents/trace/.local/output",
            "tools/agents/trace/__pycache__/file.pyc",
            "tools/agents/trace/.env.local",
            "tools/agents/trace/secrets/note",
            "tools/agents/trace/credentials.json",
            "tools/agents/trace/key.key",
            "tools/agents/trace/state.lock",
        ):
            self.create(Path(other))

        before = fingerprint([self.target, self.target])

        self.assertEqual(sorted(self.files), list(before))
        self.assertEqual(
            "ba7816bf8f01cfea414140de5dae2223"
            "b00361a396177a9cb410ff61f20015ad",
            before[self.test],
        )

    def test_scenario_tracks_lab_and_scenario_helpers(self):
        test = Path("tests/scenarios/tools/lab/test_isolation.py")
        helper = test.parent / "lifetime.py"
        lab = Path("tools/lab/execution/supervisor.py")
        target = SimpleNamespace(path=test, inputs=(test,))
        for path in (test, helper, lab):
            self.create(path)

        before = fingerprint([target])

        self.assertTrue({test, helper, lab}.issubset(before))
        self.assertNotIn(self.source, before)
        self.assertNotIn(self.fixture, before)

    def test_dispatch_detects_edits_with_unchanged_timestamps(self):
        before = fingerprint([self.target])
        for path in self.files:
            original = path.stat()
            path.write_bytes(b"xyz")
            times = (original.st_atime_ns, original.st_mtime_ns)
            os.utime(path, ns=times)

        after = fingerprint([self.target])

        expected = tuple(f"CHANGED {p}" for p in sorted(self.files))
        self.assertEqual(expected, changes(before, after))
        self.assertEqual((), changes(after, after))

    def test_recheck_finds_renames_additions_and_missing_files(self):
        before = fingerprint([self.target])
        new = self.fixture.rename(self.fixture.with_name("new.json"))
        added = self.source.with_name("more.py")
        self.create(added)
        self.extra.unlink()
        self.test.unlink()

        with self.assertRaises(FileNotFoundError):
            fingerprint([self.target])

        after = fingerprint([self.target], allow_missing=True)
        self.assertCountEqual(
            [
                f"MISSING {self.extra}",
                f"MISSING {self.test}",
                f"MISSING {self.fixture}",
                f"ADDED {new}",
                f"ADDED {added}",
            ],
            changes(before, after),
        )

    def test_rejects_nonlocal_or_private_explicit_inputs(self):
        link = Path("alias")
        link.symlink_to(self.source.parent)
        hard = Path("copy.py")
        os.link(self.extra, hard)
        for path in (
            self.source.absolute(),
            Path("tools/../documents/sample.md"),
            link / self.source.name,
            hard,
            self.source.parent,
            Path(".local/private"),
            Path(".config/local.toml"),
            Path("old/notes"),
            Path("local/notes"),
            Path("tests/.env"),
            Path("tools/credentials.json"),
        ):
            with self.subTest(path=path):
                self.target.inputs = (path,)
                with self.assertRaises((ValueError, OSError)):
                    fingerprint([self.target], allow_missing=True)

    def test_never_follows_a_replaced_implementation_directory(self):
        folder = self.source.parents[1]
        folder.rename("other")
        folder.symlink_to(Path("other").absolute())

        with self.assertRaises((OSError, ValueError)):
            fingerprint([self.target])

    def test_stage_is_private_and_never_replaces_a_run(self):
        before = fingerprint([self.target])

        directory = stage("run-1", before)
        expected = Path(".cache/test-runner/runs/run-1")
        self.assertEqual(expected, directory)
        lock = directory / "inputs.lock"
        self.assertEqual(0o700, directory.stat().st_mode & 0o777)
        self.assertEqual(0o600, lock.stat().st_mode & 0o777)
        saved = lock.read_bytes()
        expected = {str(p): value for p, value in before.items()}
        self.assertEqual(expected, json.loads(saved))

        with self.assertRaises(FileExistsError):
            stage("run-1", {})
        self.assertEqual(saved, lock.read_bytes())

    def test_stage_refuses_escape_and_linked_cache(self):
        for name in ("", ".", "..", "../escape", "/absolute"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    stage(name, {})

        Path("other").mkdir()
        Path(".cache").symlink_to("other")
        with self.assertRaises((OSError, ValueError)):
            stage("run", {})
        self.assertEqual([], list(Path("other").iterdir()))

    def planned(self, test, *, scenarios=False, inputs=()):
        manifest = test.with_name("manifest.json")
        self.create(test)
        options = {"inputs": list(inputs)}
        if scenarios:
            test.write_bytes(
                b"class Trip:\n    def test_return(self): pass\n"
            )
            options["memory_mib"] = 128
            options["cases"] = {"Trip.test_return": {}}
        data = {"files": {test.name: options}}
        manifest.write_text(json.dumps(data), encoding="utf-8")

        selection = Selection(files=[test], manifests=[manifest])
        result = plan(selection, scenarios=scenarios)
        self.assertEqual({}, result.errors)
        return result.targets

    def test_synthetic_suites_need_no_implementation_tree(self):
        for name, scenarios in (
            ("components/home", False),
            ("components/tools", False),
            ("scenarios/tools", True),
            ("scenarios/tools/travel", True),
        ):
            with self.subTest(name=name):
                test = Path("tests") / name / "test_trip.py"
                targets = self.planned(test, scenarios=scenarios)

                before = fingerprint(targets)

                self.assertIn(test, before)
                self.assertIn(test.with_name("manifest.json"), before)
                self.assertNotIn(self.source, before)
                self.assertNotIn(self.fixture, before)

    def test_docs_include_knowledge_and_only_declared_config(self):
        test = Path("tests/components/tools/agents/docs/test_docs.py")
        configs = (
            ".config/ai-rulez/config.toml",
            ".config/mise.toml",
            ".config/mise.lock",
        )
        knowledge = Path("documents/knowledge")
        guide = knowledge / "guides/start.md"
        roles = knowledge / ".agent-instructions"
        role = roles / "developer/README.md"
        excluded = (
            roles / ".private/notes.md",
            roles / "secrets/draft.md",
            knowledge / ".hidden/draft.md",
            Path("documents/work/item.md"),
            Path(".config/ai-rulez/generated.json"),
        )
        for path in (guide, role, *map(Path, configs), *excluded):
            self.create(path)

        targets = self.planned(test, inputs=configs)
        before = fingerprint(targets)
        self.assertIn(guide, before)
        self.assertIn(role, before)
        self.assertTrue(set(map(Path, configs)).issubset(before))
        self.assertTrue(set(excluded).isdisjoint(before))
        self.assertNotIn(guide, fingerprint([self.target]))

        role.write_bytes(b"edited")
        after = fingerprint(targets)
        self.assertEqual((f"CHANGED {role}",), changes(before, after))

        undeclared = self.planned(test)
        hashes = fingerprint(undeclared)
        self.assertTrue(set(map(Path, configs)).isdisjoint(hashes))

    def test_only_tracked_implicit_files_in_a_git_checkout(self):
        Path(".git").mkdir()
        personal = self.source.with_name("personal.py")
        self.create(personal)
        tracked = b"\0".join(os.fsencode(p) for p in self.files)
        index = SimpleNamespace(returncode=0, stdout=tracked + b"\0")

        with patch("subprocess.run", return_value=index) as listing:
            before = fingerprint([self.target])

        self.assertEqual(self.files, set(before))
        self.assertNotIn(personal, before)
        command = listing.call_args.args[0]
        self.assertIn("ls-files", command)
        self.assertNotIn("--others", command)

    def test_linked_worktree_ignores_foreign_git_settings(self):
        Path(".git").write_text("gitdir: ../main/.git/worktrees/lab")
        foreign = {
            "GIT_INDEX_FILE": "empty-index",
            "GIT_DIR": "other",
            "GIT_WORK_TREE": "other",
            "GIT_COMMON_DIR": "other",
            "GIT_CONFIG_COUNT": "0",
        }

        def list_files(command, *, capture_output, env=None):
            child = os.environ if env is None else env
            names = os.fsencode(self.helper) + b"\0"
            if foreign.keys() & child.keys():
                names = b""
            return SimpleNamespace(returncode=0, stdout=names)

        with patch.dict(os.environ, foreign):
            with patch("subprocess.run", side_effect=list_files):
                before = fingerprint([self.target])
                self.helper.write_text("changed")
                after = fingerprint([self.target], allow_missing=True)
            for name, value in foreign.items():
                self.assertEqual(value, os.environ[name])

        expected = (f"CHANGED {self.helper}",)
        self.assertEqual(expected, changes(before, after))

    def test_tracked_helper_links_cannot_escape_the_inventory(self):
        Path(".git").mkdir()
        names = os.fsencode(self.helper) + b"\0"
        index = SimpleNamespace(returncode=0, stdout=names)
        self.helper.unlink()
        self.helper.symlink_to(self.extra.absolute())

        with patch("subprocess.run", return_value=index):
            with self.assertRaisesRegex(ValueError, "page.py"):
                fingerprint([self.target])

            self.helper.unlink()
            self.create(self.helper)
            parent = self.helper.parent
            parent.rename("original")
            parent.symlink_to(Path("original").absolute())
            with self.assertRaisesRegex(ValueError, "documents"):
                fingerprint([self.target], allow_missing=True)

    def test_broken_index_never_uses_untracked_files(self):
        Path(".git").mkdir()
        failure = SimpleNamespace(returncode=1, stdout=b"")
        with patch("subprocess.run", return_value=failure):
            with self.assertRaises(OSError):
                fingerprint([self.target])

    def test_working_tree_bytes_override_an_unchanged_listing(self):
        Path(".git").mkdir()
        tracked = (self.source, self.runner)
        names = b"\0".join(os.fsencode(path) for path in tracked)
        listing = SimpleNamespace(returncode=0, stdout=names + b"\0")

        with patch("subprocess.run", return_value=listing):
            before = fingerprint([self.target])

            for path in (*tracked, self.extra):
                path.write_bytes(b"xyz")
            after = fingerprint([self.target], allow_missing=True)

        self.assertCountEqual(
            [
                f"CHANGED {self.source}",
                f"CHANGED {self.runner}",
                f"CHANGED {self.extra}",
            ],
            changes(before, after),
        )
