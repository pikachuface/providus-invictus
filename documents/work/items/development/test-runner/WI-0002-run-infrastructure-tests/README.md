---
status: in-review
---

# Run infrastructure tests locally (WI-0002)

Run component tests or select directories with `run-tests.sh`.

<details open>
<summary><strong>Contents</strong></summary>

- [Scope](#scope)
- [Implementation](#implementation)
- [Verify the runner](#verify-the-runner)

</details>

## Scope

Run local Python suites, report results by file and show which
steps ran. Keep the runner’s self-tests and simulated previews
separate from project results. See [Run local tests][guide] for
commands and examples.

See [WI-0008][suites] for the move to components and scenarios.
Running native OpenTofu tests from the runner remains deferred.

See the [draft warnings](proposals/) about stale bytecode and
shell completion after switching worktrees.

## Implementation

The [runner] and its [self-tests] share the same layout.

| Folder | Responsibility |
| --- | --- |
| `discovery/` | Select files and load test suites. |
| `execution/` | Run suites, track steps and coordinate progress. |
| `results/` | Record outcomes and calculate totals. |
| `reporting/` | Render live progress, result trees and Markdown. |
| `shell/` | Parse arguments and provide help and completion. |

`__main__.py` selects the mode. The launcher scopes Python’s
bytecode cache to the checkout. The runner isolates test imports
in a fresh cache for each run.

## Verify the runner

The [launcher tests][launch] use disposable checkouts to exercise
missing tests, broken suites and stale bytecode. The [CLI tests]
compare the manual and completions with the command definitions.

- [x] Discover nested Python tests and skip fixtures.
- [x] Run self-tests independently of project execution.
- [x] Show the failing file and keep subsequent results.
- [x] Match the terminal and Markdown reports.
- [x] Return a failing status when no project tests run.
- [x] Preview outcomes without running tests or changing reports.
- [x] Keep the manual and both completions in sync with help.
- [x] Load local suites even if a dependency ships `tests/`.
- [x] Preserve step diagnostics through skipped cleanup.

[guide]: ../../../../../knowledge/guides/development/test-runner.md
[suites]:
  ../WI-0008-organise-component-tests-and-scenarios/README.md
[runner]: ../../../../../../tools/test-runner/
[self-tests]: ../../../../../../tests/components/tools/test-runner/
[launch]:
  ../../../../../../tests/components/tools/test-runner/test_launch.py
[CLI tests]:
  ../../../../../../tests/components/tools/test-runner/shell/test_cli.py
