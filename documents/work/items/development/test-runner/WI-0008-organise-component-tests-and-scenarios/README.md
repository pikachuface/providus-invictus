---
status: in-progress
---

# Organise component tests and scenarios (WI-0008)

Find the tests for a change and choose when to run scenarios
that can start guests or need extra resources.

<details open>
<summary><strong>Contents</strong></summary>

- [Why separate the suites?](#why-separate-the-suites)
- [Current change](#current-change)
- [Resource checks](#resource-checks)
- [Run history checks](#run-history-checks)
- [Input change checks](#input-change-checks)
- [Execution lock checks](#execution-lock-checks)
- [Scenario directory checks](#scenario-directory-checks)
- [Manifest checks](#manifest-checks)
- [Migration checks](#migration-checks)
- [Later infrastructure checks](#later-infrastructure-checks)

</details>

## Why separate the suites?

**Components verify what we've built.**
**Scenarios verify what we can do with it.**

The [lab][lab] has both. A stand-in can tell us whether the
supervisor rejects missing cleanup evidence. Starting a fresh
guest after the launcher dies answers a different question.
We want to find both checks without starting a guest by accident.

The owner agreed to [group tests by what they check][placement]
and keep execution a separate choice. The runner’s own tests
belong beside the other component suites, but must still run
independently when a project suite or its execution module
fails to load.

## Current change

**[Scenario scheduling][scheduling]** passed the checks below.
This item stays open pending owner review and merges.

- [x] In a temporary checkout, four synthetic files with one
  case each ran together. The fifth started only after one
  failed an assertion and confirmed cleanup. History retained
  the failure and the report kept plan order.
- [x] With synthetic budgets of 8 MiB each for RAM and disk,
  the 6 MiB and 2 MiB files ran together. The 5 MiB file waited.
- [x] In separate CLI checks, `SIGINT` and `SIGKILL` interrupted
  the scheduler during a synthetic launch. In both runs,
  `tearDownModule` and registered cleanup ran and a second
  launch was denied. A clean exit after `SIGINT` cleared the
  markers. After `SIGKILL`, a [pending marker][pending] blocked
  a retry through the other launcher.
- [x] The scheduler ran all eight diskless KVM cases in sequence.
  No processes remained in the private PID namespace.

## Resource checks

**[PR #54][preflight] passed 283/283 runner self-tests and 169
component tests**. All 16 manifests verified and all 8 isolated
KVM scenarios passed.

- [x] With both RAM and storage short, we chose `recheck` then
  `skip` in a pseudo-terminal. Only the smaller case in the same
  file ran. The [resource check][resources] reported `INCOMPLETE`
  with exact required and available amounts for both resources.
- [x] The unattended run stopped before importing scenarios.

## Run history checks

**[PR #53][archives] passed 248/248 runner self-tests and 169/169
component tests**. All 16 manifests verified and all 8 diskless
KVM scenarios passed.

- [x] An interruption during staging left published [run
  history][history] intact. A retry skipped an invalidated run
  when comparing results.
- [x] Review rechecked damaged metadata, symlink redirection,
  permissions and cache update failure.

## Input change checks

**[PR #52][hashes] passed 223/223 runner self-tests and 169/169
component tests**, including a Git worktree run. All 16 manifests
verified and all 8 isolated diskless KVM scenarios passed.

- [x] An edit that preserved file size and timestamp still
  [invalidated the run][inputs]. Independent review confirmed
  the report named the test that declared the input and that
  cleanup ran.
- [x] Rerunning with unchanged inputs still executed the tests.

## Execution lock checks

**[PR #51][ownership] passed 196/196 runner self-tests and
169/169 component tests.** All **8/8 diskless KVM scenarios**
passed with extra PID and network isolation. No guests remained.

We checked [execution locks][locks] with both launchers in two
disposable Git worktrees sharing one private `HOME`.

- [x] A duplicate component request failed before test imports.
  An unrelated component ran concurrently.
- [x] While one synthetic launch held the scheduler lock, the
  second runner could start neither the same case nor another.
- [x] Killing the synthetic runner left a `.pending` marker that
  blocked a retry in the second checkout. In a separate check,
  confirmed disposal allowed a retry.

## Scenario directory checks

**[PR #50][directories] added [scenario directory selection][scope].**
[PR #48][move] ran only the components in a mixed selection.
That could look like a successful run of everything requested.
Reject mixed paths before importing tests so the caller can
split the request.

The coordinator ran **8/8 scoped diskless KVM scenarios** in
private PID and disconnected network namespaces. All passed
and no processes remained.

The independent **171/171 runner self-tests** passed in a
disposable copy using synthetic scenarios without guests.

- [x] Both launchers ran only the selected cases once despite
  overlapping paths. An empty selection exited 1 without
  falling back. Missing prerequisites gave `ERROR`.
- [x] Without opt-in, a scenario path alone gave `ZERO TESTS`
  and exit 1. Mixed paths and invalid scenario directories
  failed before test imports with exit 2.
- [x] Checked help, the generated manual and Bash and Zsh
  suggestions. Verification, self-tests and previews still
  rejected directory arguments.

## Manifest checks

**[PR #49][manifests] passed [manifest verification][verify].**

- [x] Both launchers verified **16 manifests** with `--verify`.
- [x] One run reported a renamed test’s missing declaration,
  stale entries and an undeclared scenario together. The import
  marker was never created and the previous report stayed intact.
- [x] `--self-test` passed **163/163** even with a component
  manifest removed.
- [x] The author and an independent reviewer each reproduced a
  duplicate scenario from `load_tests`. No tests ran and module
  cleanup completed.

## Migration checks

**[PR #48][move] passed the migration checks at
[`89d501f`][migration].** We checked the move separately from
new runner capabilities so a new test couldn’t hide a missing one.

- [x] All 310 original method IDs from [`2d1b541`][base] on
  [PR #47][isolation] matched after mapping the paths below.
  No symlinks replaced the old directories.

  | Under `tests/` at the base | Under `tests/` after the move |
  | --- | --- |
  | `agents/docs/` | `components/tools/agents/docs/` |
  | `agents/trace/` | `components/tools/agents/trace/` |
  | `lab/` | `components/tools/lab/` |
  | `test-runner/` | `components/tools/test-runner/` |
  | `scenarios/lab/` | `scenarios/tools/lab/` |

- [x] `./bin/run-tests` ran **167/167 component tests** by default.
  `./tests/run-tests.sh tests/ tests/components/` also ran all
  167 with overlapping paths. Both runs passed.
- [x] Mixed selections ran only components. Selecting the
  self-test or scenario directory alone printed `ZERO TESTS`
  and exited 1.
- [x] **136/136 runner self-tests** passed, including one new
  shell completion check. Self-tests ran with a broken project
  execution module. Both `--self-test` and `--mock-test` left
  the previous report byte for byte unchanged.
- [x] Synthetic cases confirmed that `--scenarios` ran only
  scenarios and treated skips and missing prerequisites as
  errors. All three standalone modes rejected directories.
- [x] **8/8 diskless KVM scenarios** passed in an extra
  disconnected network namespace and a private PID namespace.
  No processes remained. No live router was involved.
- [x] Checked live headings and subjects, terminal and Markdown
  paths, help, manual, Bash and Zsh completions, [guide][guide]
  examples and local documentation links.

## Later infrastructure checks

Keep native OpenTofu execution and targeted mutation testing
for separate follow-up work. The [native tests][native] stay
with the router. A future component test could run them in a
disposable copy, change one setting and check that the intended
assertion catches it. A provider startup failure would prove
nothing about that assertion.

[lab]: ../../../../../../tools/lab/README.md
[placement]:
  ../../../../../knowledge/conventions/general/testing/README.md#choose-where-to-put-a-test
[base]:
  https://github.com/pikachuface/magnum-opus/tree/2d1b5413a9fa5c15dd441205574ab5b9be0f32fa
[migration]:
  https://github.com/pikachuface/magnum-opus/commit/89d501fc5a2e3d6cb5c69d47bffc32a2d4a7d543
[isolation]: https://github.com/pikachuface/magnum-opus/pull/47
[move]: https://github.com/pikachuface/magnum-opus/pull/48
[manifests]: https://github.com/pikachuface/magnum-opus/pull/49
[directories]: https://github.com/pikachuface/magnum-opus/pull/50
[ownership]: https://github.com/pikachuface/magnum-opus/pull/51
[hashes]: https://github.com/pikachuface/magnum-opus/pull/52
[archives]: https://github.com/pikachuface/magnum-opus/pull/53
[preflight]: https://github.com/pikachuface/magnum-opus/pull/54
[guide]: ../../../../../knowledge/guides/development/test-runner.md
[scheduling]:
  ../../../../../knowledge/guides/development/test-runner.md#which-scenarios-can-overlap
[resources]:
  ../../../../../knowledge/guides/development/test-runner.md#check-scenario-resources
[history]:
  ../../../../../knowledge/guides/development/test-runner.md#find-a-saved-run
[inputs]:
  ../../../../../knowledge/guides/development/test-runner.md#check-for-changed-inputs
[locks]:
  ../../../../../knowledge/guides/development/test-runner.md#resolve-a-lock-conflict
[pending]:
  ../../../../../knowledge/guides/development/test-runner.md#check-a-pending-launch
[scope]:
  ../../../../../knowledge/guides/development/test-runner.md#select-scenario-directories
[verify]:
  ../../../../../knowledge/guides/development/test-runner.md#verify-manifests
[native]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
