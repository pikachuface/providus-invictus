# Run local tests

Choose a suite and check which tests ran in your checkout.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose what to run](#choose-what-to-run)
  - [Select scenario directories](#select-scenario-directories)
  - [Check scenario resources](#check-scenario-resources)
  - [Guest disks](#guest-disks)
  - [Which scenarios can overlap?](#which-scenarios-can-overlap)
  - [Ctrl+C](#ctrlc)
- [Verify manifests](#verify-manifests)
- [Write a manifest](#write-a-manifest)
  - [Components and runner self-tests][component-example]
  - [Scenarios](#scenarios)
- [Read the results](#read-the-results)
  - [Find a saved run](#find-a-saved-run)
  - [Compare runs](#compare-runs)
  - [Check for changed inputs](#check-for-changed-inputs)
- [Resolve a lock conflict](#resolve-a-lock-conflict)
  - [Check a pending launch](#check-a-pending-launch)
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
| [All manifests](#verify-manifests) | `./bin/run-tests --verify` |
| Component tests | `./bin/run-tests` |
| Lab components | `./bin/run-tests tests/components/tools/lab` |
| All 13 scenarios with [CHR][image] and [OpenTofu][tofu] | `./bin/run-tests --scenarios` |
| Diskless | `./bin/run-tests --scenarios tests/scenarios/tools/lab` |
| CHR only | [First boot, console or OpenTofu apply][select] |
| The runner itself | `./bin/run-tests --self-test` |
| Simulated results | `./bin/run-tests --mock-test` |
| Options and exit codes | `./bin/run-tests --help` or `-h` |

The [original launcher] `./tests/run-tests.sh` still accepts the
same arguments. Both launchers run tests from the repository root.
Read the manual with `man ./tools/test-runner/shell/run-tests.1`.

The default run selects [`tests/components/`][components].
Passing `tests/` still selects the same suite. To narrow it,
pass one or more component directories. Relative paths start
at the repository root even if you launch from elsewhere.
Overlapping selections run each file once.

Use `--verify`, `--self-test` or `--mock-test` **alone**. All three
leave the cached report and [run history](#find-a-saved-run)
untouched. The [runner’s own tests][self] check only their own
manifests, so a broken component manifest won’t stop them.
The preview loads no suites.

The runner looks for `unittest` cases in `test_*.py` files.
It skips `expected/`, `simulation/` and `__pycache__/` even
when selected directly.

The launcher sets `PYTHONPYCACHEPREFIX` to this checkout’s
`.cache/python/` for the runner and its children. The runner
uses a fresh temporary directory for test imports. Your shell
keeps its original setting even if a test fails.

### Select scenario directories

Put **`--scenarios` first**. A scenario run can start [KVM
guests][lab] and replace the project report. **Without a directory**
it selects all four directories. For CHR, [prepare the image][image]
on the [lab SSD](#guest-disks). For the apply check, also
[prepare OpenTofu][tofu]. Check [resource limits][limits].
The runner downloads nothing.

To narrow the selection, pass one or more directories under
[`tests/scenarios/`][scenarios]. Overlapping paths run each
test once.

**Diskless KVM only** runs eight isolation and cleanup cases
without a guest disk or image.

```sh
./bin/run-tests --scenarios tests/scenarios/tools/lab
```

**CHR first boot only** runs two cases that stop at the
[login prompt][boot] without sending input.

```sh
./bin/run-tests --scenarios \
  tests/scenarios/infrastructure/network/router-os
```

**CHR console only** runs two [read-only checks][console].
One proves login. The other matches nine roles to Ethernet
interfaces and checks which one the initial DHCP client uses.

```sh
./bin/run-tests --scenarios \
  tests/scenarios/infrastructure/network/router-os-console
```

For **first boot and console together**, select both directories.
This runs four cases without the diskless suite or OpenTofu.

```sh
./bin/run-tests --scenarios \
  tests/scenarios/infrastructure/network/router-os \
  tests/scenarios/infrastructure/network/router-os-console
```

**OpenTofu on CHR** [applies the saved plan][apply] over port 3
and checks real traffic.

```sh
./bin/run-tests --scenarios \
  tests/scenarios/infrastructure/network/router-os-open-tofu
```

Missing prerequisites and skips during scenario execution
count as `ERROR` and give exit status `1`.

> *Why did I get ZERO TESTS when I selected the lab directory?*

A path alone never opts you in. Without `--scenarios`, selecting
only a scenario directory gives `ZERO TESTS` and exits `1`.
Selecting only `tests/components/tools/test-runner/` does the
same. Use `--self-test` for that suite.

- **Exit 1.** If the selected directories contain no tests,
  the runner never falls back to the full suite.
- **Exit 2.** A missing directory, file, symlink, `..` or path
  outside the scenario tree invalidates a scenario selection.
  Mixing component and scenario paths also stops the command
  **before test imports**, even without `--scenarios`. Run the
  two suites separately.

### Check scenario resources

Before importing scenario tests, the runner compares each case’s
[estimates](#scenarios) with the same [Linux readings][capacity].
This initial check reserves nothing. Available resources can
change before a case starts.

- **RAM** starts at `MemAvailable` minus 256 MiB of headroom.
  The runner caps this at the smallest remaining memory allowance
  in its cgroup and visible ancestors. On cgroup v2 it considers
  both `memory.high` and `memory.max`.
- **Scratch space** (`storage_mib`) covers temporary files and
  captured standard output and error. Each worker gets a private
  `TMPDIR` under `.cache/test-runner/runs/<id>/`.
- **Guest disks** (`guest_disk_mib`) use the space available
  on the [lab SSD mount](#guest-disks).
- **Reports** need 1 MiB for staging in `.cache/test-runner/`
  and 1 MiB for history in `.local/test-results/`. The runner
  also checks free inodes where reported.

The runner counts free space once per filesystem, even across
bind mounts. Preflight first checks each case on its own.
If scratch and guest disks share a filesystem, it groups the
remaining cases by file. It checks each case’s scratch estimate
plus the largest guest disk estimate in its group.

If a case won’t fit, look for its name and the shortfall, such
as `NOT ENOUGH RAM (required 512 MiB, available 384 MiB)`.
When standard input and standard error are both terminals,
the runner [offers these choices][preflight].

- **`recheck`** measures again for the whole selection after
  you free resources.
- **`skip`** omits **all cases that failed either check** and
  runs any that fit. This choice requires known capacity and
  enough space and inodes for both reports.
- **`stop`** ends the run before importing scenarios. Pressing
  Enter or closing the input does the same.

If either stream is redirected, the runner stops on a preflight
problem without prompting or automatically skipping cases.

Stopping or skipping here gives **`INCOMPLETE` and exit `1`**,
even if every case that ran passed. For each case you skip,
the report shows `SKIPPED BY USER` and the required and
available amounts.

### Guest disks

Only a scenario run with a positive `guest_disk_mib` estimate
needs an SSD mount. Diskless runs and ordinary checks need no
access to `/srv`.

Use an existing Linux mount at `/srv/magnum-opus/storage/ssd`
or set `MAGNUM_OPUS_LAB_SSD` to the absolute path of another
mount dedicated to this project. A bind mount works. Never
reuse a playground mount or its data. **Before launching**, save
any override path for [recovery](#check-a-pending-launch).

The [mount check][mount] rejects a plain directory, symlinks
and nested mounts before any guest disk write. If `runs/`
already exists, your account must own it and only you may
have write access.

In a [`Scenario`][steps], call `self.before_boot()` before
writing a disk or starting a guest. It returns a `Path` to a
private `runs/<run-id>/` under the mount, or `None` for a
diskless case. Write only regular disk files directly in that
directory. Don’t create links or subdirectories.

During a disk grant, `self.guest_directory_identity` gives you
`(device, inode)`. The [scheduler][worker] reads both numbers
with `os.fstat()` on its open directory descriptor. Pass the
original pair with the path to the [lab supervisor][cleanup].
Recomputing the pair from the path could silently accept a
replacement directory. Diskless launches and `self.disposed()`
clear the identity.

Keep read-only [images][image] and [OpenTofu files][tofu] in
`images/` and `open-tofu/` beside `runs/`. The runner neither
fetches nor verifies them. The lab checks its image before boot.

Call `self.disposed()` only after confirming [lab cleanup][cleanup].
Later disk launches in the same file reuse the directory. Include
files left by earlier launches in your peak estimate. The runner
[checks cleanup](#check-a-pending-launch) before removing disks.

### Which scenarios can overlap?

Within one `--scenarios` run, the [scheduler] can run up to
**four independent files** at once, each in its own worker
process. Cases in one file run in sequence and share fixtures.
The lab has four files, one per directory. They cover eight
[diskless cases][lab-manifest], two [first boots][boot], two
[console checks][console] and one [OpenTofu apply][apply].

For each file, the scheduler takes the largest RAM, scratch and
guest disk estimates separately across cases that passed preflight.
Disk files can remain until the worker exits. On a shared
filesystem, the scheduler adds **peak scratch and peak guest
disk space** even if different cases need them.

Suppose one case needs 8 MiB of scratch space and 20 MiB of
guest disks. With both reports on that filesystem, it needs
**30 MiB free**. The next case in the file needs 28 MiB of
scratch space and no guest disk. Running both needs **48 MiB**
for scratch and disks, or **50 MiB free** including reports.

The scheduler subtracts running workers’ peaks from the last
idle reading. A new worker must fit both that budget and a
fresh measurement. A smaller file can start while a larger
one waits.

Before each lab launch, the scheduler rechecks the case’s
[inputs](#check-for-changed-inputs) and available resources.
To be conservative, it requires the **full request** to fit
what’s free now, even when a repeat launch reuses disk files.
The worker keeps exclusive use of the lab until the scheduler
confirms cleanup, results and worker exit.

Other files can continue after a failed assertion. The scheduler
stops with an error if a worker disappears, capacity is unknown
or no waiting file fits even when idle.

### Ctrl+C

**Ctrl+C** blocks new launches without cancelling an active
guest. Its check can still finish. The [scheduler] gives running
workers up to **25 seconds** to clean up before terminating any
stuck workers. It waits up to **80 seconds** instead if an
**active case holds a granted guest disk**. A disk request from
another case in the same file doesn’t extend the wait.

**Read the terminal output.** Interrupting the scheduler saves
no report. Any cached report belongs to an earlier run.
Check [pending markers](#check-a-pending-launch) before retrying.

## Verify manifests

After changing a manifest declaration or adding, moving or
renaming tests, run this command **alone**, without directories
or other flags.

```sh
./bin/run-tests --verify
```

It checks component, runner and scenario manifests against the
files in your checkout. It reads scenario source without
importing or executing test code. It never probes host resources,
starts a guest or changes test outputs, including the last report.

- **Exit 0.** Look for the number of verified manifests and
  `No tests ran.` Then run the affected tests separately.
- **Exit 1.** Check the paths in the diagnostic. Add missing
  declarations, remove stale entries or correct invalid inputs.
  Finding no manifests also fails. Run `--verify` again.
- **Exit 2.** Check the arguments. You can’t scope `--verify`
  to one directory.

> *Does successful verification mean my scenarios will run?*

No. Verification checks methods defined directly on top-level
classes. Inheritance or a custom loader can change which cases
Python loads. An explicit `--scenarios` run compares the loaded
cases with the manifest before running that file. A mismatch
fails the check. You still need the [lab prerequisites][lab].

## Write a manifest

Create one `manifest.json` in **each directory that directly
contains** `test_*.py` files, including new test directories.
List each file once by filename under `files`. A parent manifest
doesn’t cover subdirectories. Remove the manifest when you move
the last test out. Leave helper-only directories without one.

The runner checks the selected manifests before importing tests.
The manifest and test source are automatic inputs. Use `inputs`
for additional files, one path per file from the repository root.
Use regular files without links. Avoid duplicates, directories,
globs, `./`, `..` and private files. The only allowed hidden
input is the OpenTofu provider lock file:

```text
infrastructure/network/sites/home/open-tofu/router-os/.terraform.lock.hcl
```

### For example

#### Components and runner self-tests

Suppose your directory has two test files and only the launcher
tests need `bin/run-tests`. Declare the files once, regardless
of how many test methods they contain. Use `{}` when there are
no additional inputs or settings.

```json
{
  "files": {
    "test_launch.py": {
      "inputs": ["bin/run-tests"]
    },
    "test_command.py": {}
  }
}
```

#### Scenarios

List **every scenario test method** under `cases` using
`ClassName.test_method`. Each case inherits the file settings.
Case inputs extend the file inputs. A case can override any
resource estimate.

Use whole MiB. Each case must have a positive `memory_mib`
after overrides. `storage_mib` and `guest_disk_mib` default to
0 and cannot be negative. Only scenarios accept `guest_disk_mib`.
Estimate peak use across the whole process tree for the
[resource check](#check-scenario-resources).

If you skip every case in a file, the runner leaves it
unimported. To run a subset, it checks the full suite against
the manifest before [filtering cases][suites]. Only standard
`unittest.TestSuite` trees support a subset. Custom suites
can still run in full.

The diskless lab estimates **512 MiB of RAM and 8 MiB of
scratch space** for each of its eight cases. Suppose only the extra
link case needs 1024 MiB of RAM. Here’s how you’d change
[`tests/scenarios/tools/lab/manifest.json`][lab-manifest].

```json
{
  "files": {
    "test_isolation.py": {
      "inputs": ["tests/scenarios/tools/lab/lifetime.py"],
      "memory_mib": 512,
      "storage_mib": 8,
      "cases": {
        "IsolationTests.test_normal_shutdown": {},
        "IsolationTests.test_extra_link": {"memory_mib": 1024},
        "IsolationTests.test_swapped_handles": {},
        "IsolationTests.test_interrupted_creation": {},
        "IsolationTests.test_interrupted_before_boot": {},
        "IsolationTests.test_interrupted_guest": {},
        "IsolationTests.test_stalled_launcher": {},
        "IsolationTests.test_cleanup_failure": {}
      }
    }
  }
}
```

## Read the results

Look for **Component tests**, **Scenario tests** or
**Runner self-tests** in live progress. Check the exit status
too. A successful preview can show simulated failures and even
`ZERO TESTS`.

| Exit status | Meaning |
| --- | --- |
| `0` | Successful verification, run, preview or help request |
| `1` | Failed, incomplete or empty run, lock or report error |
| `2` | Invalid arguments or directories. No tests ran. |

Component and scenario runs share `.cache/test-runner/overview.md`.
Even an empty selection can replace this cached report. An invalid
directory or a [lock conflict](#resolve-a-lock-conflict) stops the
new run before it writes a report.

The runner tries to print `Started <path>  <case>` to standard
error as it authorises each scenario case. A full pipe can drop
a notice. Use the detailed results to check what ran.

After scheduling ends, the runner replays scenario results,
steps and captured output grouped by file in plan order,
regardless of which worker finished first. The counter tracks
tests. Steps never increase the count.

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
the log. To save the result tree for a component or scenario
run, redirect standard output.

```sh
mkdir -p .cache/test-runner
./bin/run-tests --self-test 2> .cache/test-runner/progress.log
```

### Find a saved run

Open `.local/test-results/<id>/overview.md` in the checkout
where you ran the tests. Each published run has its own directory.
Use `finished_ns` in `results.json` to order runs by finish time.
Run IDs aren’t chronological.

| File | What to look for |
| --- | --- |
| `overview.md` | Tests, steps and diagnostics |
| `results.json` | Outcome, planned tests, results and changes |
| `inputs.lock` | Input paths and their initial SHA-256 hashes |

The [runner][history] stages the hashes before test imports in
`.cache/test-runner/runs/<id>/inputs.lock`. It publishes all
three files together, then updates the cached report.

- **Failed tests** still get an archive. Changed inputs, a
  preflight stop or an explicit resource skip give `INCOMPLETE`.
  See `user_skips` in `results.json` for the cases you skipped
  and why.
- **Interruption before publication** can leave staged files
  or a hidden temporary directory under `.local/test-results/`.
  Ignore those partial copies. A selection with no planned
  tests creates no archive.
- **`Cannot save history`** means the command exits `1`. Check
  the terminal or cached report for the error.
- **`Cannot write .cache/test-runner/overview.md`** also gives
  exit `1`. The archive may already be saved, even with outcome
  `PASS`. Read it directly. The cached copy may be older.

Keep both locations private and out of Git. The runner creates
run directories with mode `0700` and report files with `0600`.
Diagnostics can include local paths and test data. Review them
before sharing.

### Compare runs

**`Inputs since run <id>`** lists differences between the starting
inputs of two runs. These notices alone never fail or skip tests.

The runner uses the most recently finished valid archive in this
checkout with exactly the same component files or scenario cases,
regardless of argument order. A completed failure can qualify.
It skips `INCOMPLETE` runs, missing files and archives that fail
checksum checks. With no valid match, it runs the selection
without a comparison.

In `results.json`, follow `previous_id` to the earlier run and
read `notices` for the differences. Check `input_changes` for
changes **during** the current run.

### Check for changed inputs

> *Every test passed. Why did the run exit 1?*

Look for **Test inputs** in the terminal and `ADDED`, `MISSING`
or `CHANGED` beside a path in the report. A change detected
**during execution** invalidates the run, even if every test passed.
Finish your edits, check the listed paths and rerun the same
selection. Restoring a file after detection won’t rescue the run.

The [saved hashes](#find-a-saved-run) leave source files editable.
Matching hashes never cause the runner to skip a selected test.

The runner checks selected test sources, manifests and explicit
[`inputs`](#write-a-manifest). In a Git checkout it also checks
relevant tracked files, including the runner, launchers and the
selected tool’s implementation and tests. It reads your working
files, including unstaged edits. Unrelated parts of the checkout
stay outside the selection.

Checks run before suite imports and execution, between scenario
cases, before lab launches and at the end. Once the runner
detects a change, it starts no further suites or scenarios.
Remaining work appears as `BLOCKED`. A component file already
running can finish.

An edit restored between checks can escape detection. So can an
untracked helper. Declare extra dependencies explicitly in the
manifest, even if a test imports them.

## Resolve a lock conflict

If you see **`is locked`**, check the other terminal or worktree.
Wait for the active run to finish, then retry. The last owner
record lists a run ID, PID and target. It can be stale. Never
stop a process based on that PID alone or delete a lock file
to force a retry.

For component and scenario runs, both launchers [acquire
locks][locks] for the entire selection before importing test
modules. They lock each selected component file
by its repository path and each scenario by path and case.
If any lock is busy, the new run releases any locks it acquired
and exits `1` immediately. Source files remain editable.

Separate commands can run different component files concurrently.
A **per-user scheduler lock** allows only one scenario command
at a time. [Workers can overlap](#which-scenarios-can-overlap)
within that command.

This coordinates cooperating launchers across worktrees using
the **same account and stable `HOME`**. Separate accounts or
different home directories have no such guarantee. Keep the two
runner directories private to your account (`0700`, files `0600`).

- `~/.cache/magnum-opus/` holds `.lock` files.
- `~/.local/state/magnum-opus/` holds separately locked `.owner`
  records and `.pending` markers. Clearing the cache cannot
  release ownership or clear an unresolved launch.

### Check a pending launch

Before starting a worker, the scheduler creates a `.pending`
marker for **each ready case in that file**. A marker can exist
even if the case never started. Once a worker starts, the
scheduler waits for cleanup evidence, valid results, a clean
[worker exit][worker] and an empty worker process group before
removing any guest disks and clearing the corresponding markers.

**`Scenario cleanup unconfirmed`** means evidence is missing.
A single `.pending` marker blocks all further scenario runs,
including those from other worktrees sharing that home. The
runner never clears a marker based on its age or a missing PID.

If CHR dies during the first of two console cases, expect one
disk and **two markers** even though the second case never ran.
The error names one marker at a time.

**If anything is uncertain, leave everything in place.**
Never switch `HOME` to bypass the check.

1. Match the named marker’s run ID and case to the original
   run. Confirm that run has stopped.
2. Account for the worker and its children. Confirm that nothing
   launched or verify [lab cleanup][cleanup] for that run.
   For [guest disks](#guest-disks), check `runs/<run-id>/` on
   the original mount. If the scheduler died, the marker gives
   you the run ID but no mount path. If you used an override,
   use the path you saved before launch. Never infer the mount
   from a new shell.
3. If the run directory remains, verify that you own it and it
   contains only this run’s disposable disks. On the host, run
   `lsof -t` on each disk. It must print nothing. Don’t use
   `fuser` here. It misses a guest inside the lab’s sandbox.
   Then remove only those disks and that run’s empty directory.
4. Remove **only the unchanged marker named in the error**.
   Retry the command. If it names another marker, repeat these
   checks for that marker.

This protects against **runner process failure**. The operating
system releases the process locks when the runner dies. An
outstanding marker remains. There is no recovery guarantee for
power loss, a host crash or lost state files.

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
`--mock-test`. Try these prefixes with either launcher.

| Before Tab | Suggested directory |
| --- | --- |
| `./bin/run-tests tests/` | `tests/components/` |
| `./bin/run-tests --scenarios tests/` | `tests/scenarios/` |

Bash and Zsh keep suggesting scenario directories after the
first selection. Neither suggests runner self-test directories
or directories after a standalone flag.

If the launcher path contains spaces, escape each one with a
backslash for **Tab** completion. For example, type
`/tmp/my\ checkout/bin/run-tests --mo` and press **Tab**.
If you quote the whole path, the command still runs. Bash and
Zsh may still complete filenames, but they won’t offer the
runner’s suggestions for flags and test directories.

After switching worktrees, source the script again from the
new root. Suggestions come from the checkout you last sourced.

## Name a test and its steps

First [choose where the test belongs][placement]. Both suites
can use [`Scenario`][steps] to display steps. The directory
determines which suite discovers the test.

Ordinary Python imports can still load scenario code. Keep
imports free of side effects and do no lab work in module or
class hooks. Under `tests/scenarios/`, subclass `Scenario`. Make
`self.require_scenarios()` the first statement in `setUp()`.
Without opt-in it skips the test.

Scenarios must cooperate with the scheduler. Call
`self.before_boot()` before each lab launch and wait for it to
return. Call `self.disposed()` only after confirming [cleanup]
or that nothing launched. Clean up even on failure or cancellation.
Wait for child processes to exit and leave no detached children.
The runner cannot guarantee cleanup for arbitrary code.

Name the method `test_...` and give it a display title in the
form **Subject - Action - Expected result**.

- The runner takes the subject from the path below
  `tests/components/` or `tests/scenarios/`, such as
  `tools/agents/trace` or `tools/lab`.
- Put the action and expected result on the first line of the
  method’s docstring. Without one, live progress uses the
  method name.

### For example

Imagine a reporting tool under `tools/reports/`. In a disposable
checkout, create `tests/components/tools/reports/test_empty.py`.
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

Save this as `tests/components/tools/reports/manifest.json`.
The test uses the runner’s step helper but runs as a component,
so you only need the filename.

```json
{
  "files": {
    "test_empty.py": {}
  }
}
```

From the root, run `./bin/run-tests --verify` first. Once it
passes, run `./bin/run-tests tests/components/tools/reports`
or `../bin/run-tests tests/components/tools/reports` from `tests/`.
Look for `tools/reports - Empty report - Contains no results`
with both steps marked `OK`.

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

[component-example]: #components-and-runner-self-tests
[update]: #update-the-manual-and-completions
[launcher]: ../../../../bin/run-tests
[select]: #select-scenario-directories
[lab]: ../../../../tools/lab/README.md
[limits]: ../../../../tools/lab/README.md#choose-a-check
[boot]: ../../../../tools/lab/README.md#read-the-evidence
[console]: ../../../../tools/lab/README.md#check-the-chr-console
[image]: ../../../../tools/lab/README.md#prepare-the-chr-image
[tofu]: ../../../../tools/lab/README.md#prepare-opentofu
[apply]: ../../../../tools/lab/README.md#apply-the-saved-plan
[lab-manifest]: ../../../../tests/scenarios/tools/lab/manifest.json
[capacity]: ../../../../tools/test-runner/execution/linux_capacity.py
[mount]: ../../../../tools/test-runner/execution/guest_storage.py
[preflight]: ../../../../tools/test-runner/execution/capacity.py
[scheduler]: ../../../../tools/test-runner/execution/scheduler.py
[worker]: ../../../../tools/test-runner/execution/worker_process.py
[suites]: ../../../../tools/test-runner/discovery/suites.py
[cleanup]: ../../../../tools/lab/README.md#trace-cleanup
[locks]: ../../../../tools/test-runner/execution/locks.py
[history]: ../../../../tools/test-runner/reporting/history.py
[original launcher]: ../../../../tests/run-tests.sh
[components]: ../../../../tests/components/
[scenarios]: ../../../../tests/scenarios/
[self]: ../../../../tests/components/tools/test-runner/
[placement]: ../../reference/architecture/repository.md#test-suites
[steps]: ../../../../tools/test-runner/execution/steps.py
[cli]: ../../../../tools/test-runner/shell/cli.py
