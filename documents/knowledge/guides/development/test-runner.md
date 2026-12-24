# Run local tests

Choose a suite and check which tests ran in your checkout.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose what to run](#choose-what-to-run)
- [Read the results](#read-the-results)
- [Enable Tab completion](#enable-tab-completion)
- [Name a test and its steps](#name-a-test-and-its-steps)
- [Update the manual and completions][update]

</details>

## Choose what to run

The [launcher] needs `/bin/sh` and Python 3.9 or later on your
`PATH` as `python3`. Run these commands from the repository root.
**Execute the launcher** as shown. Sourcing it can replace your
current shell with the runner.

| What do you want to check? | Command |
| --- | --- |
| Project tests excluding scenarios | `./bin/run-tests` |
| Only the scenario suite | `./bin/run-tests --scenarios` |
| The runner itself | `./bin/run-tests --self-test` |
| Simulated results | `./bin/run-tests --mock-test` |
| Options and exit codes | `./bin/run-tests --help` or `-h` |

The [original launcher] `./tests/run-tests.sh` still accepts the
same arguments. Both launchers run tests from the repository root.
Read the manual with `man ./tools/test-runner/shell/run-tests.1`.

Use `--self-test` or `--mock-test` alone. Both leave the project
report unchanged. The preview loads no suites.

Use **`--scenarios` alone** to run the suite under
`tests/scenarios/`. A scenario run **replaces the project report**
and can start a [local diskless KVM guest][lab]. The runner
downloads nothing. With `--scenarios`, missing prerequisites
and skips count as `ERROR` and give exit status `1`.

To narrow a **project run**, pass one or more directories under
`tests/`. Relative arguments start at the repository root even
when you launch from another directory. Overlapping selections
run each file once.

The runner looks for `unittest` cases in `test_*.py` files.
It skips `expected/`, `simulation/`, `__pycache__/` and
[`tests/test-runner/`][self], even if you select them directly.
Project discovery excludes `tests/scenarios/` and its descendants.
Selecting only existing directories in that tree gives
`ZERO TESTS` and exit status `1`.

> *Why do I see ZERO TESTS when I can see test files?*

If the checkout only has runner self-tests, the default project
selection is empty. Run `./bin/run-tests --self-test` to
check the runner.

The launcher sets `PYTHONPYCACHEPREFIX` to this checkout’s
`.cache/python/` for the runner and its children. The runner
uses a fresh temporary directory for test imports. Your shell
keeps its original setting even if a test fails.

## Read the results

Check the suite name and the exit status. A successful preview
can show simulated failures and even `ZERO TESTS`.

| Exit status | Meaning |
| --- | --- |
| `0` | Successful run, preview or help request |
| `1` | Failed run, empty selection or error saving the report |
| `2` | Invalid arguments or directories. No tests ran. |

One invalid directory stops the whole selection. Project and
scenario runs share `.cache/test-runner/overview.md`.
Even an empty selection replaces the previous project report.

The counter tracks tests. Steps appear under their test and
never increase the count.

| Step | Meaning |
| --- | --- |
| `RUNNING` | The step is in progress. |
| `OK` | The step succeeded. |
| `FAIL` | An assertion failed. |
| `ERROR` | An unexpected error interrupted execution. |
| `BLOCKED` | A planned step never started. |
| `SKIP` | The step was intentionally skipped. |

To save a plain progress log, redirect standard error. Try it
with the self-tests, then look for the totals at the end of
the log. For project runs, the result tree goes to standard
output.

```sh
mkdir -p .cache/test-runner
./bin/run-tests --self-test 2> .cache/test-runner/progress.log
```

## Enable Tab completion

**Source the completion script** for your shell to enable
suggestions for both launchers in the current session.

**Zsh**

```zsh
source ./tools/test-runner/shell/completions/run-tests.zsh
```

**Bash**

```bash
source ./tools/test-runner/shell/completions/run-tests.bash
```

Type `./bin/run-tests --mo` and press **Tab** to complete
`--mock-test`. Use `tests/` to browse project directories.

If the launcher path contains spaces, escape each one with a
backslash for **Tab** completion. For example, type
`/tmp/my\ checkout/bin/run-tests --mo` and press **Tab**.
If you quote the whole path, the command still runs. Bash and
Zsh may still complete filenames, but they won’t offer the
runner’s suggestions for flags and test directories.

After switching worktrees, source the script again from the
new root. Suggestions come from the checkout you last sourced.

## Name a test and its steps

The runner controls discovery. Ordinary Python imports can
still load scenario code. Keep imports free of side effects
and do no lab work in module or class hooks.

Under `tests/scenarios/`, subclass [`Scenario`][steps]. Make
`self.require_scenarios()` the first statement in `setUp()`.
Without opt-in it skips the test. Start lab work only after
that call returns.

Name the method `test_...` and give it a display title in the
form **Project - Scenario - Expected result**.

- The first directory under `tests/` supplies the project name.
  The runner replaces hyphens and underscores with spaces and
  uses title case.
- Put just the scenario and expected result on the first line
  of the method’s docstring. Without one, live progress uses
  the method name.

### For example

In a disposable checkout, save this as `tests/reports/test_empty.py`.
Declare dependent steps up front so the runner can show which
ones were blocked. For a single action, use `with self.step(...)`.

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

Run `./bin/run-tests tests/reports` from the root or
`../bin/run-tests tests/reports` from `tests/`. Look for
`Reports - Empty report - Contains no results` with both steps
marked `OK`.

Change `"[]"` to `"["` and run it again. The read step shows
`ERROR` and the count check stays `BLOCKED`. Restore `"[]"`
and check that both steps pass again.

## Update the manual and completions

After changing command options in [`shell/cli.py`][cli], regenerate
the manual and both completion scripts from the repository root.

```sh
PYTHONPATH=tools/test-runner python3 -B -m shell.cli
```

Run `./bin/run-tests --self-test` to check that the files
match the command definitions.

[update]: #update-the-manual-and-completions
[launcher]: ../../../../bin/run-tests
[lab]: ../../../../tools/lab/README.md
[original launcher]: ../../../../tests/run-tests.sh
[self]: ../../../../tests/test-runner/
[steps]: ../../../../tools/test-runner/execution/steps.py
[cli]: ../../../../tools/test-runner/shell/cli.py
