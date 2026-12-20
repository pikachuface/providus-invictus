import inspect
import unittest
from importlib import import_module
from pathlib import Path

from model.paths import REPOSITORY, module_name

# Purpose:
#   Load the cases owned by one file in either test mode.
#   Reject methods unittest would mark as passed without running.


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


def load_suite(path: Path) -> unittest.TestSuite:
    # Separate modules can share a filename across sites.
    module = import_module(module_name(path))
    if Path(module.__file__) != REPOSITORY / path:
        raise ImportError(f"Expected {path}, got {module.__file__}")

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
