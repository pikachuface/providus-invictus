import inspect
import sys
import unittest
from contextlib import contextmanager
from importlib import import_module
from importlib.machinery import PathFinder
from importlib.util import module_from_spec
from pathlib import Path

from discovery.manifests import check_suite
from discovery.paths import REPOSITORY, TESTS, module_name

# Purpose:
#   Load the cases owned by one file in either test mode.
#   Reject methods unittest would mark as passed without running.


# Keep test imports local even if a dependency ships a tests package.
def use_local_tests() -> None:
    spec = PathFinder.find_spec(TESTS.name, [str(REPOSITORY)])
    # Leave regular packages to Python so their setup still runs.
    if spec is not None and spec.loader is None:
        sys.modules[TESTS.name] = module_from_spec(spec)


class SuiteLoader(unittest.TestLoader):
    def getTestCaseNames(self, case):
        names = super().getTestCaseNames(case)
        if not names and hasattr(case, "runTest"):
            names = ["runTest"]

        hooks = (
            "setUp",
            "tearDown",
            "setUpClass",
            "tearDownClass",
        )
        for name in (*hooks, *names):
            method = getattr(case, name)
            if (
                inspect.isgeneratorfunction(method)
                or inspect.isasyncgenfunction(method)
            ):
                raise TypeError(f"{name}: tests cannot be generators")

            if not inspect.iscoroutinefunction(method):
                continue
            if name in hooks:
                raise TypeError(f"{name}: use a synchronous method")
            if not issubclass(case, unittest.IsolatedAsyncioTestCase):
                raise TypeError(
                    f"{name}: use unittest.IsolatedAsyncioTestCase"
                )
        return names


@contextmanager
def isolated_module_cleanups():
    # unittest can run its global cleanups but cannot detach them.
    # Keep entries opaque. Loading and execution must stay serial.
    stack = getattr(unittest.case, "_module_cleanups", None)
    if not isinstance(stack, list):
        raise RuntimeError("Unsupported unittest cleanup stack")

    previous = stack.copy()
    stack.clear()
    try:
        yield stack
    finally:
        # Failed imports and empty modules get no module teardown.
        try:
            if stack:
                unittest.case.doModuleCleanups()
        finally:
            stack[:] = previous


def load_suite(
    path: Path, *, scenario_targets=None, admitted_cases=None,
    on_abandon=None,
) -> unittest.TestSuite:
    with isolated_module_cleanups() as stack:
        # Separate modules can share a filename across sites.
        module = import_module(module_name(path))
        if Path(module.__file__) != REPOSITORY / path:
            message = f"Expected {path}, got {module.__file__}"
            raise ImportError(message)

        suite = collect_tests(module)
        # A rejected suite never reaches setUpModule.
        if scenario_targets is not None:
            cases = check_suite(path, suite, scenario_targets)
            # Validate load_tests against the full file before
            # selecting the original instances in their loaded order.
            if admitted_cases is not None:
                suite = select_cases(
                    path, suite, cases, admitted_cases
                )
        if stack and suite.countTestCases():
            abandon = defer_module_cleanups(module, stack)
            if on_abandon is not None:
                on_abandon(abandon)
        return suite


def select_cases(path, suite, cases, admitted):
    if admitted == cases.keys():
        return suite
    if not admitted or not admitted <= cases.keys():
        raise ValueError(f"{path}: invalid case selection")
    require_standard_suite(path, suite)
    return unittest.TestSuite(
        test for name, test in cases.items() if name in admitted
    )


def require_standard_suite(path, suite):
    # Rebuilding any custom wrapper could bypass its run() checks.
    if type(suite) is not unittest.TestSuite or "run" in vars(suite):
        raise ValueError(f"{path}: cannot filter a custom suite")
    for child in suite:
        if isinstance(child, unittest.TestSuite):
            require_standard_suite(path, child)


def defer_module_cleanups(module, stack):
    # In a combined suite the previous module's teardown runs
    # inside the next suite. Only setUpModule is late enough.
    pending = stack.copy()
    setup = getattr(module, "setUpModule", None)

    def transfer(destination):
        destination.extend(pending)
        pending.clear()
        if setup is None:
            del module.setUpModule
        else:
            module.setUpModule = setup

    def start_module():
        transfer(stack)
        if setup is not None:
            setup()

    def abandon():
        # A stopped run never calls setUpModule for later suites.
        if pending:
            with isolated_module_cleanups() as isolated:
                transfer(isolated)

    module.setUpModule = start_module
    stack.clear()
    return abandon


def collect_tests(module) -> unittest.TestSuite:
    loader = SuiteLoader()
    suite = unittest.TestSuite()
    loaded = set()
    for _, case in inspect.getmembers(module, inspect.isclass):
        if case.__module__ != module.__name__ or case in loaded:
            continue
        if issubclass(case, unittest.TestCase):
            suite.addTests(loader.loadTestsFromTestCase(case))
            loaded.add(case)

    # Let the caller distinguish a skipped loader from a run case.
    if hasattr(module, "load_tests"):
        return module.load_tests(loader, suite, None)
    return suite
