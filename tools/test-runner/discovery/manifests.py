"""Plan the selected tests without importing them."""

import json
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from discovery.manifest_inputs import check_file, input_file
from discovery.paths import SCENARIOS, TESTS
from discovery.scenario_cases import check_suite, differences
from discovery.scenario_cases import source_cases


@dataclass(frozen=True)
class Target:
    path: Path
    case: Optional[str]
    inputs: tuple[Path, ...]
    memory_mib: int
    storage_mib: int
    guest_disk_mib: int = 0


@dataclass(frozen=True)
class Plan:
    targets: tuple[Target, ...]
    errors: dict[Path, str]


def plan(selection, *, scenarios: bool) -> Plan:
    """Return manifest issues separately from selection.errors."""
    # A rejected test can explain a declaration but must never run.
    rejected = defaultdict(set)
    for path in selection.errors:
        if path.match("test_*.py"):
            rejected[path.parent].add(path.name)

    folders = defaultdict(set)
    for path in selection.files:
        if path not in selection.errors:
            folders[path.parent / "manifest.json"].add(path)
    manifests = set(selection.manifests)

    targets = []
    errors = {}
    for manifest in sorted(folders.keys() | manifests):
        paths = folders[manifest]
        if manifest not in manifests:
            names = ", ".join(sorted(path.name for path in paths))
            errors[manifest] = f"{manifest}: missing for {names}"
            continue

        issues = []
        try:
            entries = folder_targets(
                manifest,
                paths,
                rejected[manifest.parent],
                scenarios,
                issues,
            )
            targets.extend(entries)
        except (OSError, ValueError, RecursionError) as error:
            issues.append(str(error))
        if issues:
            errors[manifest] = "\n".join(
                f"{manifest}: {issue}" for issue in issues
            )

    if errors:
        return Plan((), errors)
    targets.sort(key=lambda target: (target.path, target.case))
    return Plan(tuple(targets), {})


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def folder_targets(manifest, paths, rejected, scenarios, issues):
    root = SCENARIOS if scenarios else TESTS / "components"
    if (
        manifest.name != "manifest.json"
        or not manifest.is_relative_to(root)
    ):
        raise ValueError(f"expected manifest.json under {root}/")
    check_file(manifest)
    data = json.loads(
        manifest.read_text(encoding="utf-8"),
        object_pairs_hook=unique_keys,
    )
    if not isinstance(data, dict) or data.keys() != {"files"}:
        raise ValueError("expected an object with only 'files'")
    files = data["files"]
    if not isinstance(files, dict) or not files:
        raise ValueError("expected a non-empty files object")

    discovered = {path.name for path in paths}
    for name in sorted(files.keys() - discovered - rejected):
        issues.append(f"{name!r}: no matching local test file")

    for path in sorted(paths):
        if path.name not in files:
            issues.append(f"{path.name}: missing from files")
            continue

        try:
            check_file(path)
            options = files[path.name]
            base = Target(path, None, (manifest, path), 0, 0)
            if scenarios:
                yield from scenario_targets(base, options, issues)
            else:
                yield configure(base, options, issues)
        except (OSError, ValueError, SyntaxError) as error:
            issues.append(f"{path.name}: {error}")


def scenario_targets(base, options, issues):
    path = base.path
    if not isinstance(options, dict):
        raise ValueError("expected an object with cases")
    settings = options.copy()
    cases = settings.pop("cases", None)
    if not isinstance(cases, dict) or not cases:
        raise ValueError("expected a non-empty cases object")

    defaults = configure(base, settings, issues, scenario=True)
    for issue in differences(cases.keys(), source_cases(path)):
        issues.append(f"{path.name}: {issue}")

    for case, overrides in cases.items():
        target = replace(defaults, case=case)
        yield configure(target, overrides, issues, scenario=True)


def configure(target, options, issues, *, scenario=False):
    label = target.path.name
    if target.case is not None:
        label += f" {target.case!r}"
    if not isinstance(options, dict):
        issues.append(f"{label}: expected an object")
        return target

    allowed = {"inputs", "memory_mib", "storage_mib"}
    if scenario:
        allowed.add("guest_disk_mib")
    for field in sorted(options.keys() - allowed):
        issues.append(f"{label}: unknown field {field!r}")

    memory = options.get("memory_mib", target.memory_mib)
    storage = options.get("storage_mib", target.storage_mib)
    guest = options.get("guest_disk_mib", target.guest_disk_mib)
    if type(memory) is not int or memory < 0:
        issues.append(f"{label}: memory_mib must be an integer >= 0")
    elif target.case is not None and memory == 0:
        issues.append(f"{label}: memory_mib must be positive")
    if type(storage) is not int or storage < 0:
        issues.append(f"{label}: storage_mib must be an integer >= 0")
    if scenario and (type(guest) is not int or guest < 0):
        issues.append(
            f"{label}: guest_disk_mib must be an integer >= 0"
        )

    inputs = additional_inputs(target, label, options, issues)
    return replace(
        target,
        inputs=inputs,
        memory_mib=memory,
        storage_mib=storage,
        guest_disk_mib=guest,
    )


def additional_inputs(target, label, options, issues):
    inputs = set(target.inputs)
    names = options.get("inputs", [])
    if not isinstance(names, list):
        issues.append(f"{label}: inputs must be a list of files")
        names = []
    for index, name in enumerate(names):
        try:
            path = input_file(name)
            if path in inputs:
                raise ValueError("duplicate input")
            inputs.add(path)
        except (OSError, ValueError) as error:
            issues.append(f"{label}: inputs[{index}]: {error}")
    return tuple(sorted(inputs))
