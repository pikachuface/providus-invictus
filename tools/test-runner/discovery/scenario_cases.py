"""Compare explicit scenario names with source and loaded tests."""

import ast
import unittest
from collections import Counter

from discovery.paths import module_name


def source_cases(path):
    # Static verification covers direct methods on top-level classes.
    # Inheritance, decorators and load_tests can change the suite.
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    classes = set()
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if node.name in classes:
            raise ValueError(f"duplicate class {node.name}")
        classes.add(node.name)

        functions = (ast.FunctionDef, ast.AsyncFunctionDef)
        methods = [
            child.name
            for child in node.body
            if isinstance(child, functions)
        ]
        tests = [name for name in methods if name.startswith("test")]
        if not tests:
            tests = [name for name in methods if name == "runTest"]
        for name in tests:
            yield f"{node.name}.{name}"


def differences(expected, actual):
    counts = Counter(actual)
    for name in sorted(expected - counts.keys()):
        yield f"{name!r}: declared scenario missing"
    for name in sorted(counts.keys() - expected):
        yield f"{name!r}: unregistered scenario"
    for name, count in counts.items():
        if count > 1:
            yield f"{name!r}: duplicate scenario"


def loaded_cases(suite, module):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from loaded_cases(test, module)
            continue
        if not isinstance(test, unittest.TestCase):
            raise ValueError("expected a unittest case")
        case = type(test)
        if case.__module__ != module:
            raise ValueError(f"foreign case from {case.__module__}")
        name = f"{case.__qualname__}.{test._testMethodName}"
        yield name, test


def check_suite(path, suite, targets):
    """Check a loaded scenario file before any of its tests run."""
    expected = {t.case for t in targets if t.path == path}
    if not expected or None in expected:
        raise ValueError(f"{path}: no scenario declarations")

    actual = list(loaded_cases(suite, module_name(path)))
    names = [name for name, test in actual]
    issues = list(differences(expected, names))
    if issues:
        raise ValueError(f"{path}: " + "\n".join(issues))
    return dict(actual)
