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
- [Input change checks](#input-change-checks)
- [Execution lock checks](#execution-lock-checks)
- [Scenario directory checks](#scenario-directory-checks)
- [Manifest checks](#manifest-checks)
- [Migration checks](#migration-checks)
- [Planned changes](#planned-changes)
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

**[Keep local run history][history]** so you can compare a retry
with the failed run after the cached report changes.

- [ ] Finish two runs and interrupt a third before publication.
  Check that both archives survive and the third stays unpublished.
- [ ] Repeat the same selection in a different order. Check that
  the comparison uses the latest valid completed match, skipping
  damaged, incomplete and unrelated runs.
- [ ] Make the cache update fail after publication. Expect exit 1
  and a readable archive. Check that verification, previews and
  runner self-tests leave history untouched.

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

## Planned changes

Each step below gets a separate PR after local run history.
Keep scenario opt-in and independent runner self-tests throughout.

- [ ] **Resource preflight and explicit skips.** Compare each
  scenario’s RAM and storage requests with available resources
  before starting. Simulate a shortfall for each resource.
  Offer to stop or skip the affected cases. Check that a user
  skip records the reason, required and available amounts.
  Never count it as a pass or silently skip a case.
- [ ] **Bounded scheduling.** Run independent scenarios together
  when they fit. Give two small cases enough room to overlap
  and a larger one enough to run alone. Check that it waits,
  then starts after resources are released. Repeat with a
  failed case and check that its reservation is released.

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
[guide]: ../../../../../knowledge/guides/development/test-runner.md
[history]:
  ../../../../../knowledge/guides/development/test-runner.md#find-a-saved-run
[inputs]:
  ../../../../../knowledge/guides/development/test-runner.md#check-for-changed-inputs
[locks]:
  ../../../../../knowledge/guides/development/test-runner.md#resolve-a-lock-conflict
[scope]:
  ../../../../../knowledge/guides/development/test-runner.md#select-scenario-directories
[verify]:
  ../../../../../knowledge/guides/development/test-runner.md#verify-manifests
[native]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
