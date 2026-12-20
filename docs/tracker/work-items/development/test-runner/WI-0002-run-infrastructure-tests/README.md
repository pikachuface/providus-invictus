---
status: in-review
---

# Run infrastructure tests locally (WI-0002)

Run all project tests or select directories with `run-tests.sh`.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose what to run](#choose-what-to-run)
- [Use shell shortcuts](#use-shell-shortcuts)
- [Follow a test](#follow-a-test)
- [Name the steps](#name-the-steps)
- [Find the right folder](#find-the-right-folder)
- [Verify the runner](#verify-the-runner)

</details>

## Choose what to run

Use Python 3.9 or later. Run `./tests/run-tests.sh` from the
repository root. Choose directories under `tests/` using paths
relative to that root.

| Arguments | Selection |
| --- | --- |
| None | All project tests under `tests/` |
| One or more directories | Each matching project test once |
| `--self-test` alone | Only the runner's own tests |
| `--mock-test` alone | Preview simulated results |
| `-h` or `--help` | Show commands and exit codes |

**Project runs** discover `unittest` cases in `test_*.py` files.
Skip `expected/`, `simulation/` and `__pycache__/`.
Read the latest report in `.cache/test-runner/overview.md`.

The launcher sets `PYTHONPYCACHEPREFIX` to this checkout's
`.cache/python/` for the runner and its children. Each run uses
a fresh subdirectory for test imports. Your shell keeps its
original setting even if a test fails.

**Self-tests** live in `tests/test-runner/`. Run them with
`--self-test` alone. This preserves the project report.
Project runs skip this directory even when named explicitly.

**Preview** the display with `./tests/run-tests.sh --mock-test`.
The preview loads no suites and leaves the project report alone.
A successful preview exits with status 0, even when it shows a
simulated failure.

An empty project selection prints **ZERO TESTS** and exits with
status 1. The help examples use the launcher you called.
Invalid arguments exit with status 2 before any tests run.

## Use shell shortcuts

Enable **Tab completion** for this session. From the repository
root, run the line for your shell.

**Zsh**

```zsh
source ./tools/test-runner/shell/completions/run-tests.zsh
```

**Bash**

```bash
source ./tools/test-runner/shell/completions/run-tests.bash
```

Type `./tests/run-tests.sh --mo` and press **Tab** to complete
`--mock-test`. Use `tests/` to browse project directories.

Read the manual with `man ./tools/test-runner/shell/run-tests.1`.

## Follow a test

The counter shows the current test and the total discovered.
Steps belong to their test. They never increase the count.

| Status | Meaning |
| --- | --- |
| `RUNNING` | The current test or step is in progress. |
| `OK` | The step succeeded. |
| `FAIL` | An assertion failed. |
| `ERROR` | An unexpected error interrupted execution. |
| `BLOCKED` | An earlier interruption prevented a planned step. |
| `SKIP` | The test or step was intentionally skipped. |

Save a plain progress log with `./tests/run-tests.sh 2> run.log`.
Redirected standard output contains the project result tree.

## Name the steps

Use **Project - Scenario - Expected result**. The first directory
under `tests/` supplies the project. The first line of the test
docstring describes the scenario and expected result.

### For example

Use `with self.step(...)` for a single action. Declare dependent
steps up front so the display can show which ones were blocked.

```python
import json

from execution.steps import Scenario


class ReportTests(Scenario):
    def test_empty_report(self):
        """Empty report - Contains no results"""
        read = self.step("Read the report")
        verify = self.step("Check the result count")

        with read:
            results = json.loads("[]")

        with verify:
            self.assertEqual(0, len(results))
```

## Find the right folder

Start in `tools/test-runner/`. The self-tests mirror this layout
under `tests/test-runner/`.

| Folder | Responsibility |
| --- | --- |
| `discovery/` | Select files and load test suites. |
| `execution/` | Run suites, track steps and coordinate progress. |
| `results/` | Record outcomes and calculate totals. |
| `reporting/` | Render live progress, result trees and Markdown. |
| `shell/` | Parse arguments and provide help and completion. |

`__main__.py` selects the mode. `test_launch.py` covers all three.

After changing command options, regenerate the manual and both
completion scripts from the same definitions in `shell/cli.py`.

```sh
PYTHONPATH=tools/test-runner python3 -B -m shell.cli
```

## Verify the runner

Use local examples to reproduce a missing test or a broken suite.

- [x] Discover nested Python tests and skip fixtures.
- [x] Run self-tests independently of project execution.
- [x] Show the failing file and keep subsequent results.
- [x] Match the terminal and Markdown reports.
- [x] Return a failing status when no project tests run.
- [x] Preview outcomes without running tests or changing reports.
- [x] Keep the manual and both completions in sync with help.
- [x] Load local suites even if a dependency ships `tests/`.
- [x] Preserve step diagnostics through skipped cleanup.

**Deferred** — Run OpenTofu when the first infrastructure suite
needs it. Use simulated results until then.
