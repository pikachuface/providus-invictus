import os
import sys
import unittest
from contextlib import ExitStack, contextmanager
from functools import partial
from pathlib import Path
from uuid import uuid4

from discovery.inputs import changes, check_parents, fingerprint
from discovery.manifests import plan
from discovery.paths import REPORT, REPOSITORY, SCENARIOS, SELF_TESTS
from discovery.selection import select_scenarios, select_tests
from discovery.suites import load_suite
from execution import capacity, scheduler
from execution.locks import LockError, hold
from execution.progress import LiveResults, Progress
from reporting import history
from reporting.live_display import LiveDisplay
from reporting.markdown_report import write_report
from reporting.terminal_tree import show_tree
from results.python_results import describe_error, safe_message
from results.result_tree import UNSUCCESSFUL, ResultItem, build_tree
from shell.cli import print_empty_selection, print_problem

INPUTS_CHANGED = "Test inputs changed"
DEFAULT_SSD = "/srv/magnum-opus/storage/ssd"

# Purpose:
#   Run project suites independently and publish their results
#   before returning the combined exit status to the shell.


@contextmanager
def capture_errors(path, result, *, scenarios):
    try:
        yield
    except (Exception, SystemExit) as reason:
        if isinstance(reason, unittest.SkipTest) and not scenarios:
            result.status = "SKIP"
            result.messages.append(safe_message(reason))
            return

        # A broken suite must not prevent the next one running.
        result.status = "ERROR"
        error = describe_error(sys.exc_info(), source=path)
        result.messages.append(error)
    finally:
        os.chdir(REPOSITORY)


def run_project(directories: list[str], *, scenarios=False) -> int:
    try:
        if scenarios:
            selection = select_scenarios(directories)
            directories = directories or [str(SCENARIOS)]
        else:
            selection = select_tests(directories)
    except (OSError, ValueError) as error:
        print_problem(f"No tests ran.\n{error}")
        return 2

    planned = plan(selection, scenarios=scenarios)
    run_id = uuid4().hex
    try:
        with hold(planned.targets, run_id) as lease:
            return run_locked(
                directories, selection, planned, lease,
                run_id=run_id, scenarios=scenarios,
            )
    except (LockError, OSError) as error:
        print_problem(f"Test run stopped. {error}")
        return 1


class ProjectInputs:
    """Keep the original inventory and the first signs of a change."""

    def __init__(self, selection, directories, *, scenarios):
        self.selection = selection
        self.directories = directories
        self.scenarios = scenarios
        self.select = select_scenarios if scenarios else select_tests
        self.problems = []
        self.staging_error = None
        self.run = None

    def start(self, planned, run_id):
        self.targets = planned.targets
        if not self.targets:
            return

        try:
            self.before = fingerprint(self.targets)
        except (OSError, ValueError) as error:
            self.problems.append(f"Cannot read test inputs. {error}")
            return

        # Locks protect the original targets. A manifest edit during
        # acquisition can change the plan before the first hash.
        current = plan(self.selection, scenarios=self.scenarios)
        if current.errors:
            self.problems.extend(current.errors.values())
            return
        if current != planned:
            self.problems.append("Test plan changed. Retry.")
            changed = set(self.targets).symmetric_difference(
                current.targets
            )
            folders = {target.path.parent for target in changed}
            for folder in sorted(folders):
                self.problems.append(f"  {folder / 'manifest.json'}")
            return

        try:
            self.run = history.begin(
                self.targets, run_id, before=self.before
            )
        except OSError as error:
            # Show test results even when saving the report fails.
            self.staging_error = f"Cannot save inputs.lock. {error}"
            return

        if self.run.notices:
            print_problem(f"Inputs since run {self.run.previous_id}")
            print_problem("\n".join(self.run.notices))

    def stable(self):
        # Once invalidated, restoring the file cannot rescue the run.
        if self.problems:
            return False
        if not self.targets:
            return True

        try:
            if not os.path.samefile(".", REPOSITORY):
                raise OSError("Working directory left the repository")
            after = fingerprint(self.targets, allow_missing=True)
            self.problems.extend(
                changes(self.before, after, targets=self.targets)
            )
            self.check_selection(after)
        except (OSError, ValueError, RuntimeError) as error:
            message = f"Cannot verify test inputs. {error}"
            self.problems.append(message)
        return not self.problems

    def check_selection(self, after):
        # An untracked test can expand the selection even when
        # all tracked files are unchanged. Compare paths only.
        current = self.select(self.directories)
        original = self.selection
        selected = set(original.files) | set(original.manifests)
        found = set(current.files) | set(current.manifests)

        # Report membership changes even when the file still exists.
        added = after.keys() - self.before.keys()
        removed = self.before.keys() - after.keys()
        for path in sorted(found - selected - added):
            self.problems.append(f"ADDED {path}")
        for path in sorted(selected - found - removed):
            self.problems.append(f"MISSING {path}")
        for path, error in sorted(current.errors.items()):
            if original.errors.get(path) != error:
                message = f"Discovery error at {path}: {error}"
                self.problems.append(message)

    def check_final(self, tree, progress):
        self.stable()
        if self.staging_error:
            self.problems.append(self.staging_error)
        if self.problems:
            for problem in self.problems:
                tree.record("ERROR", problem)
            details = "\n".join(self.problems)
            progress.issue("Test inputs", "ERROR", details)


def run_locked(
    directories, selection, planned, lease, *, run_id, scenarios
):
    inputs = ProjectInputs(
        selection, directories, scenarios=scenarios
    )
    try:
        inputs.start(planned, run_id)
    except ValueError as error:
        print_problem(f"Cannot stage test inputs. {error}")
        return 1

    decision = capacity.Preflight(None, planned.targets)
    guest_root = None
    if scenarios and inputs.run is not None:
        if any(target.guest_disk_mib for target in planned.targets):
            guest_root = Path(
                os.environ.get("MAGNUM_OPUS_LAB_SSD", DEFAULT_SSD)
            )
        decision = capacity.preflight(
            planned.targets,
            measure=partial(measure_capacity, guest_root),
        )
        if not any(target.guest_disk_mib for target in decision.ready):
            guest_root = None

    with ExitStack() as pending:
        results, suites, total = load_project(
            selection, planned, pending, decision.ready, inputs.stable,
            scenarios=scenarios,
        )
        heading = "Scenario tests" if scenarios else "Component tests"
        progress = Progress(total, LiveDisplay(heading))
        for path, result in results.items():
            report_issue(progress, path, result)

        if scenarios:
            outcomes = {}
            if decision.ready and inputs.run is not None:
                outcomes = scheduler.run(
                    planned.targets,
                    ready=decision.ready,
                    scratch=worker_scratch(inputs.run),
                    guest_root=guest_root,
                    run_id=run_id,
                    lease=lease,
                    measure=partial(measure_capacity, guest_root),
                    stable=inputs.stable,
                    progress=progress,
                )
            results.update(outcomes)
            successful = all(
                item.summary() not in UNSUCCESSFUL
                for item in outcomes.values()
            )
            blocked = any(
                case.status == "BLOCKED"
                for file in outcomes.values()
                for case in file.children
            )
        else:
            successful, blocked = execute(
                suites, results, progress, inputs.stable
            )

    tree = build_tree(results)
    inputs.check_final(tree, progress)
    user_skips = tuple(
        f"{item.target.path} {item.target.case}\n{item.message}"
        for item in decision.skipped
    )
    if decision.incomplete:
        tree.status = "INCOMPLETE"
        if decision.stopped:
            tree.messages.append("Stopped before running scenarios.")
            tree.messages.extend(decision.diagnostics)
    return report_run(
        directories, tree, progress, inputs, successful,
        scenarios=scenarios, blocked=blocked, user_skips=user_skips,
    )


def worker_scratch(run):
    # Preflight may have paused while the user made space.
    directory = run.directory
    try:
        check_parents(directory / "inputs.lock")
    except ValueError as error:
        raise OSError(f"Cannot stage worker files. {error}") from None

    info = directory.stat()
    if info.st_dev != REPORT.parent.stat().st_dev:
        raise OSError(f"{directory} is outside the measured disk")
    if info.st_mode & 0o077:
        raise OSError(f"Expected private staging at {directory}")
    return REPOSITORY / directory


def measure_capacity(guest_root=None):
    if guest_root is None:
        return capacity.probe(REPORT.parent, history.HISTORY)
    return capacity.probe(
        REPORT.parent, history.HISTORY, guest_root=guest_root
    )


def report_run(
    directories, tree, progress, inputs, successful, *, scenarios,
    blocked, user_skips=(),
):
    user_skips = tuple(user_skips)
    progress.summary.skipped_by_user = len(user_skips)
    status = tree.summary()
    none_executed = not progress.summary.total and not user_skips
    empty = none_executed and status == "NO TESTS"
    if none_executed and status not in UNSUCCESSFUL:
        tree.status = "NO TESTS"
        if scenarios:
            for directory in directories:
                message = f"No tests ran in {Path(directory)}/."
                tree.messages.append(message)
        else:
            tree.messages.append("No component tests ran.")
            advice = f"Use --self-test for {SELF_TESTS}/."
            tree.messages.append(advice)

    outcome = run_outcome(tree, successful, inputs, user_skips)
    if outcome == "INCOMPLETE":
        tree = history.incomplete_tree(
            tree, user_skips, inputs.problems
        )

    if empty:
        print_empty_selection(directories)
    else:
        interrupted = blocked or bool(inputs.problems) or user_skips
        force = bool(interrupted) or not progress.summary.total
        show_tree(tree, force=force)

    saved = save_results(
        tree, progress, inputs, outcome, user_skips=user_skips
    )
    if not empty or not saved:
        progress.finish(str(REPORT) if saved else None)

    if not saved or not progress.summary.total:
        return 1
    return 0 if outcome == "PASS" else 1


def run_outcome(tree, successful, inputs, user_skips):
    if inputs.problems or user_skips:
        return "INCOMPLETE"
    status = tree.summary()
    if status in ("ERROR", "NO TESTS", "INCOMPLETE"):
        return status
    if not successful or status in UNSUCCESSFUL:
        return "FAIL"
    return "PASS"


def save_results(tree, progress, inputs, outcome, *, user_skips):
    saved = True
    if inputs.run is not None:
        try:
            history.finish(
                inputs.run, tree, outcome=outcome,
                user_skips=user_skips, input_changes=inputs.problems,
            )
        except (OSError, ValueError) as error:
            tree.record("ERROR", f"Cannot save history. {error}")
            progress.issue("Cannot save history", "ERROR", str(error))
            saved = False

    try:
        write_report(tree, destination=REPOSITORY / REPORT)
    except (OSError, ValueError) as error:
        progress.issue(f"Cannot write {REPORT}", "ERROR", str(error))
        return False
    return saved


def release_module(path, result, abandon):
    with capture_errors(path, result, scenarios=True):
        abandon()


def load_project(
    selection, planned, pending, ready, stable, *, scenarios
):
    results = {}
    errors = selection.errors | planned.errors
    for path, message in errors.items():
        results[path] = ResultItem(
            label=path.name + ("/" if path.is_dir() else ""),
            status="ERROR",
            messages=[message],
        )

    # Only the owning worker imports a scenario file.
    if scenarios:
        return results, {}, len(ready)

    # Count before execution. Import each selected module only once.
    suites = {}
    total = 0
    for target in ready:
        path = target.path
        result = ResultItem(label=path.name)
        results[path] = result
        if not stable():
            result.record("BLOCKED", INPUTS_CHANGED)
            continue
        with capture_errors(path, result, scenarios=scenarios):
            register = partial(
                pending.callback, release_module, path, result
            )
            suite = load_suite(path, on_abandon=register)
            total += suite.countTestCases()
            suites[path] = suite

    return results, suites, total


def report_issue(progress, path, result):
    if result.status and result.status != "BLOCKED":
        message = "\n".join(result.messages)
        progress.issue(str(path), result.status, message)


def execute(suites, results, progress, stable):
    successful = True
    blocked = False
    for path, suite in suites.items():
        result = results[path]
        if not stable():
            blocked = True
            result.record("BLOCKED", INPUTS_CHANGED)
            continue

        outcomes = LiveResults(progress)
        result.children = outcomes.items
        with capture_errors(path, result, scenarios=False):
            suite.run(result=outcomes)
        report_issue(progress, path, result)
        if not outcomes.wasSuccessful():
            successful = False
    return successful, blocked
