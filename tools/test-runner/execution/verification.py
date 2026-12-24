"""Check all manifests without loading test modules."""

from discovery.manifests import plan
from discovery.paths import COMPONENTS, SCENARIOS, SELF_TESTS
from discovery.selection import select_root
from shell.cli import print_empty_selection, print_problem


def verify() -> int:
    roots = (COMPONENTS, SELF_TESTS, SCENARIOS)
    errors = {}
    count = 0
    for root in roots:
        try:
            selection = select_root(root)
        except (OSError, RuntimeError) as error:
            errors[root] = f"{root}: {error}"
            continue

        planned = plan(selection, scenarios=root == SCENARIOS)
        errors.update(selection.errors)
        errors.update(planned.errors)
        count += len(selection.manifests)

    if errors:
        print_problem("Manifest verification failed. No tests ran.")
        for path in sorted(errors):
            print_problem(errors[path])
        return 1
    if not count:
        print_empty_selection([str(root) for root in roots])
        return 1

    print(f"Verified {count} manifests. No tests ran.")
    return 0
