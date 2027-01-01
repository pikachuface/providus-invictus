import json
import os
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from discovery.manifests import check_suite, plan
from discovery.paths import module_name
from discovery.selection import discover


SCENARIO = """\
from pathlib import Path
Path("imported").touch()

class Trip:
    def test_return(self):
        pass

    async def test_leave(self):
        pass
"""


class ManifestTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)

        self.component = Path("tests/components/tools/test_map.py")
        self.scenario = Path("tests/scenarios/travel/test_trip.py")
        self.write(self.component, 'raise AssertionError("import")')
        self.write(self.scenario, SCENARIO)
        self.manifest = self.component.parent / "manifest.json"
        self.trips = self.scenario.parent / "manifest.json"

    def write(self, path, text=""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def declare(self, source, settings):
        data = {"files": {source.name: settings}}
        self.write(source.parent / "manifest.json", json.dumps(data))

    def inventory(self, files, manifests, *, scenarios=False):
        selection = SimpleNamespace(
            files=files,
            manifests=manifests,
            errors={},
        )
        return plan(selection, scenarios=scenarios)

    def components(self):
        return self.inventory([self.component], [self.manifest])

    def journeys(self):
        return self.inventory(
            [self.scenario], [self.trips], scenarios=True
        )

    def trip_settings(self):
        return {
            "memory_mib": 128,
            "storage_mib": 64,
            "cases": {
                "Trip.test_return": {},
                "Trip.test_leave": {"memory_mib": 256},
            },
        }

    def test_component_files_are_ordered_and_immutable(self):
        other = self.component.with_name("test_distance.py")
        self.write(other)
        self.write(self.manifest, json.dumps({
            "files": {self.component.name: {}, other.name: {}}
        }))

        result = self.inventory(
            [self.component, other], [self.manifest]
        )
        self.assertEqual({}, result.errors)
        first, second = result.targets
        self.assertEqual(other, first.path)
        self.assertEqual(self.component, second.path)
        self.assertIsNone(first.case)
        self.assertEqual(0, first.memory_mib)
        self.assertEqual(0, first.storage_mib)
        self.assertEqual(0, first.guest_disk_mib)
        self.assertEqual({other, self.manifest}, set(first.inputs))
        with self.assertRaises(FrozenInstanceError):
            first.case = "Other.test_route"

    def test_runner_needs_only_its_own_selection(self):
        root = Path("tests/components/tools/test-runner")
        source = root / "test_runner.py"
        self.write(source)
        self.declare(source, {})
        self.write(self.manifest, "{")

        result = self.inventory([source], [root / "manifest.json"])
        self.assertEqual({}, result.errors)
        self.assertEqual([source], [t.path for t in result.targets])

    def test_manifest_required_in_each_direct_folder(self):
        parent = self.manifest.parent.parent / "manifest.json"
        self.write(parent, '{"files":{"tools/test_map.py":{}}}')

        result = self.inventory([self.component], [parent])
        self.assertIn("test_map.py", result.errors[self.manifest])
        self.assertIn("tools/test_map.py", result.errors[parent])
        self.assertEqual((), result.targets)

    def test_dotted_path_error_keeps_valid_sibling(self):
        root = Path("tests/components")
        alias = root / "scenarios.lab/test_case.py"
        self.write(alias, 'raise AssertionError("import")')
        self.declare(alias, {})
        self.declare(self.component, {})

        selection = discover([root], exclude=())
        selection.manifests = [
            self.manifest,
            alias.parent / "manifest.json",
        ]
        self.assertIn("remove dots", selection.errors[alias])

        result = plan(selection, scenarios=False)
        self.assertEqual({}, result.errors)
        target, = result.targets
        self.assertEqual(self.component, target.path)
        self.assertIn("remove dots", selection.errors[alias])

    def test_rejection_only_accounts_for_the_exact_file(self):
        rejected = self.component.with_name("test_bad.py")
        self.write(rejected)
        files = {
            self.component.name: {},
            rejected.name: {},
        }
        self.write(self.manifest, json.dumps({"files": files}))
        selection = SimpleNamespace(
            files=[self.component, rejected],
            manifests=[self.manifest],
            errors={rejected: "unusable package"},
        )

        result = plan(selection, scenarios=False)
        self.assertEqual({}, result.errors)
        target, = result.targets
        self.assertEqual(self.component, target.path)

        selection.files = [self.component]
        selection.errors = {Path("other/test_bad.py"): "rejected"}
        rejected.unlink()
        result = plan(selection, scenarios=False)
        self.assertIn(rejected.name, result.errors[self.manifest])

    def test_orphan_manifest_even_in_an_empty_selection(self):
        self.declare(self.component, {})
        self.component.unlink()

        result = self.inventory([], [self.manifest])
        self.assertIn("test_map.py", result.errors[self.manifest])

    def test_missing_and_unregistered_files_reported_together(self):
        self.declare(self.component.with_name("test_lost.py"), {})

        message = self.components().errors[self.manifest]
        self.assertIn("test_lost.py", message)
        self.assertIn("test_map.py", message)
        self.assertIn(str(self.manifest), message)

    def test_invalid_json_and_duplicate_file_keys(self):
        for text in (
            "{",
            "null",
            '{"files":{}}',
            '{"files":[]}',
            '{"files":{"test_map.py":{}}, "extra":{}}',
            '{"files":{"test_map.py":{}, "test_map.py":{}}}',
            '{"files":{"test_map.py":{"storage_mib":NaN}}}',
        ):
            with self.subTest(text=text):
                self.write(self.manifest, text)
                self.assertIn(self.manifest, self.components().errors)

    def test_file_options_are_typed_and_closed(self):
        for settings in (
            None,
            {"cases": {}},
            {"command": "run"},
            {"memory_mib": False},
            {"storage_mib": 0.1},
            {"storage_mib": -1},
            {"guest_disk_mib": 0},
            {"guest_disk_mib": 20},
            {"inputs": "tools/run.py"},
            {"inputs": [None]},
        ):
            with self.subTest(settings=settings):
                self.declare(self.component, settings)
                self.assertIn(self.manifest, self.components().errors)

    def test_only_the_provider_lock_can_be_a_hidden_input(self):
        open_tofu = Path(
            "infrastructure/network/sites/home/open-tofu"
        )
        provider_lock = open_tofu / "router-os/.terraform.lock.hcl"
        self.write(provider_lock)
        self.declare(self.component, {"inputs": [str(provider_lock)]})

        result = self.components()
        self.assertEqual({}, result.errors)
        target, = result.targets
        expected = {self.component, self.manifest, provider_lock}
        self.assertEqual(expected, set(target.inputs))

        for path in (
            Path(".config/mise.toml"),
            open_tofu / "other/.terraform.lock.hcl",
            open_tofu / "router-os/.terraform.lock.hcl.bak",
            Path("tools") / provider_lock,
            Path("router-os/.terraform.lock.hcl"),
        ):
            with self.subTest(path=path):
                self.write(path)
                self.declare(self.component, {"inputs": [str(path)]})
                self.assertIn(self.manifest, self.components().errors)

        provider_lock.unlink()
        provider_lock.symlink_to(self.component.absolute())
        self.declare(self.component, {"inputs": [str(provider_lock)]})
        self.assertIn(self.manifest, self.components().errors)

    def test_only_the_secrets_launcher_is_public(self):
        launcher = Path("bin/secrets")
        self.write(launcher)
        self.declare(self.component, {"inputs": [str(launcher)]})

        result = self.components()
        self.assertEqual({}, result.errors)
        self.assertIn(launcher, result.targets[0].inputs)

        for name in ("bin/Secrets", "tools/bin/secrets", "secrets/bin/secrets"):
            with self.subTest(name=name):
                self.write(Path(name))
                self.declare(self.component, {"inputs": [name]})
                self.assertIn(self.manifest, self.components().errors)

        launcher.unlink()
        launcher.symlink_to(self.component.absolute())
        self.declare(self.component, {"inputs": [str(launcher)]})
        self.assertIn(self.manifest, self.components().errors)

    def test_unsafe_inputs_are_not_accepted(self):
        source = Path("tools/map.py")
        self.write(source)
        self.write(Path("tools/.env"))
        self.write(Path("local/data.json"))
        self.write(Path("state.lock"))
        self.write(Path("secrets/key.py"))
        self.write(Path("tests/components/expected/copy.py"))
        Path("alias").symlink_to("tools")
        Path("tools/alias.py").symlink_to("map.py")

        for name in (
            "tools/missing.py",
            "tools",
            "tools/.env",
            "local/data.json",
            "state.lock",
            "secrets/key.py",
            "tests/components/expected/copy.py",
            "alias/map.py",
            "tools/alias.py",
            "../map.py",
            "tools/../tools/map.py",
            "tools//map.py",
            str(source.absolute()),
            "bad\x00name",
        ):
            with self.subTest(name=name):
                self.declare(self.component, {"inputs": [name]})
                message = self.components().errors[self.manifest]
                self.assertIn("inputs", message)

    def test_bad_inputs_report_fields_without_printing_values(self):
        settings = {
            "inputs": [{"password": "do-not-print"}],
            "storage_mib": -1,
        }
        self.declare(self.component, settings)

        message = self.components().errors[self.manifest]
        self.assertIn("inputs", message)
        self.assertIn("storage_mib", message)
        self.assertNotIn("do-not-print", message)

    def test_duplicate_inputs(self):
        self.write(Path("bin/map"))
        self.declare(self.component, {"inputs": ["bin/map"] * 2})

        message = self.components().errors[self.manifest]
        self.assertIn("duplicate", message.lower())

    def test_excluded_and_linked_parents_stop_discovery(self):
        self.declare(self.component, {})
        folder = self.component.parent
        alias = folder.with_name("alias")
        alias.symlink_to(folder.absolute())
        for root in (alias, folder / "simulation"):
            with self.subTest(root=root):
                source = root / self.component.name
                if root != alias:
                    self.write(source)
                    self.declare(source, {})
                manifest = root / "manifest.json"

                result = self.inventory([source], [manifest])
                self.assertIn(manifest, result.errors)
                self.assertEqual((), result.targets)

    def test_manifest_must_be_a_local_regular_file(self):
        original = Path("original.json")
        self.write(original, '{"files":{"test_map.py":{}}}')

        self.manifest.symlink_to(original.absolute())
        self.assertIn(self.manifest, self.components().errors)
        self.manifest.unlink()

        os.link(original, self.manifest)
        self.assertIn(self.manifest, self.components().errors)
        self.manifest.unlink()

        self.manifest.mkdir()
        self.assertIn(self.manifest, self.components().errors)

    def test_scenario_overrides_preserve_file_inputs(self):
        common = Path("tools/route.py")
        extra = self.scenario.parent / "map.json"
        self.write(common)
        self.write(extra)
        settings = self.trip_settings()
        settings["inputs"] = [str(common)]
        settings["cases"]["Trip.test_leave"]["inputs"] = [str(extra)]
        self.declare(self.scenario, settings)

        result = self.journeys()
        self.assertEqual({}, result.errors)
        self.assertFalse(Path("imported").exists())
        leave, back = result.targets
        self.assertEqual("Trip.test_leave", leave.case)
        self.assertEqual("Trip.test_return", back.case)
        self.assertEqual(256, leave.memory_mib)
        self.assertEqual(128, back.memory_mib)
        self.assertEqual(64, leave.storage_mib)
        self.assertEqual(0, leave.guest_disk_mib)
        shared = {self.scenario, self.trips, common}
        self.assertEqual(shared, set(back.inputs))
        self.assertEqual(shared | {extra}, set(leave.inputs))

    def test_guest_disk_overrides_leave_scratch_unchanged(self):
        settings = self.trip_settings()
        settings["guest_disk_mib"] = 20
        overrides = settings["cases"]["Trip.test_leave"]
        for request in (0, 40):
            with self.subTest(request=request):
                overrides["guest_disk_mib"] = request
                self.declare(self.scenario, settings)

                result = self.journeys()
                self.assertEqual({}, result.errors)
                leave, back = result.targets
                self.assertEqual(request, leave.guest_disk_mib)
                self.assertEqual(20, back.guest_disk_mib)
                self.assertEqual(64, leave.storage_mib)
                self.assertEqual(64, back.storage_mib)

    def test_invalid_guest_disk_requests_identify_file_and_case(self):
        for value in (True, False, -1, 1.0, "20", None, {}, []):
            with self.subTest(value=value):
                settings = self.trip_settings()
                settings["guest_disk_mib"] = value
                cases = settings["cases"]
                cases["Trip.test_leave"]["guest_disk_mib"] = value
                cases["Trip.test_return"]["guest_disk_mib"] = 0
                self.declare(self.scenario, settings)

                result = self.journeys()
                self.assertEqual((), result.targets)
                message = result.errors[self.trips]
                expected = "guest_disk_mib must be an integer >= 0"
                self.assertIn(f"test_trip.py: {expected}", message)
                case_issue = f"'Trip.test_leave': {expected}"
                self.assertIn(case_issue, message)

    def test_missing_and_unregistered_cases(self):
        settings = self.trip_settings()
        settings["cases"] = {"Trip.test_lost": {}}
        self.declare(self.scenario, settings)

        message = self.journeys().errors[self.trips]
        self.assertIn("Trip.test_lost", message)
        self.assertIn("Trip.test_leave", message)
        self.assertIn("Trip.test_return", message)

    def test_memory_can_be_set_per_case(self):
        settings = self.trip_settings()
        del settings["memory_mib"]
        self.declare(self.scenario, settings)
        message = self.journeys().errors[self.trips]
        self.assertIn("Trip.test_return", message)

        settings["cases"]["Trip.test_return"] = {
            "memory_mib": 192,
            "storage_mib": 0,
        }
        self.declare(self.scenario, settings)
        leave, back = self.journeys().targets
        self.assertEqual(64, leave.storage_mib)
        self.assertEqual(0, back.storage_mib)
        self.assertEqual(192, back.memory_mib)

    def test_duplicate_case_keys(self):
        data = json.dumps(self.trip_settings())
        repeated = '"Trip.test_return": {}'
        data = data.replace(repeated, f"{repeated}, {repeated}")
        text = '{"files": {"test_trip.py": ' + data + '}}'
        self.write(self.trips, text)

        message = self.journeys().errors[self.trips]
        self.assertIn("duplicate", message)
        self.assertIn("Trip.test_return", message)

    def test_invalid_scenario_options(self):
        for options in (
            {"cases": {}},
            {"cases": []},
            {"memory_mib": 0},
            {"memory_mib": -1},
            {"memory_mib": "1024"},
        ):
            with self.subTest(options=options):
                settings = self.trip_settings()
                settings.update(options)
                self.declare(self.scenario, settings)
                self.assertIn(self.trips, self.journeys().errors)

    def test_invalid_case_options(self):
        for options in (
            None,
            {"cases": {}},
            {"inputs": ["missing"]},
            {"memory_mib": 0},
            {"memory_mib": True},
            {"storage_mib": -1},
        ):
            with self.subTest(options=options):
                settings = self.trip_settings()
                settings["cases"]["Trip.test_leave"] = options
                self.declare(self.scenario, settings)
                self.assertIn(self.trips, self.journeys().errors)

    def test_duplicate_methods_and_invalid_syntax(self):
        self.declare(self.scenario, self.trip_settings())
        for extra in ("    def test_leave(self): pass", "if :"):
            with self.subTest(extra=extra):
                self.write(self.scenario, SCENARIO + extra)
                self.assertIn(self.trips, self.journeys().errors)

    def test_loaded_scenarios_must_match_their_declared_file(self):
        self.declare(self.scenario, self.trip_settings())
        targets = self.journeys().targets
        trip = type("Trip", (unittest.TestCase,), {
            "__module__": module_name(self.scenario),
            "test_leave": lambda self: None,
            "test_return": lambda self: None,
        })
        leave = trip("test_leave")
        back = trip("test_return")
        nested = unittest.TestSuite([back])

        suite = unittest.TestSuite([nested, leave])
        check_suite(self.scenario, suite, targets)
        self.assertEqual(2, suite.countTestCases())

        for cases in ([leave], [back, back], [leave, back, leave]):
            with self.subTest(cases=cases):
                with self.assertRaises(ValueError):
                    changed = unittest.TestSuite(cases)
                    check_suite(self.scenario, changed, targets)

        trip.__module__ = "other"
        with self.assertRaises(ValueError):
            check_suite(self.scenario, suite, targets)
