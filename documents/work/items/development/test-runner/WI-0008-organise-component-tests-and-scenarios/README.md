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

**[Select scenario directories][scope] with explicit opt-in.**
[PR #48][move] ran only the components in a mixed selection.
That could look like a successful run of everything requested.
Reject mixed paths before importing tests so the caller can
split the request.

**171/171 runner self-tests passed** in a disposable copy with
synthetic scenarios. No guest ran.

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

Each step below gets a separate PR after directory selection.
Keep scenario opt-in and independent runner self-tests throughout.

- [ ] **Per-test execution locks.** Use a lock under `.cache/`
  to prevent duplicate execution across CLI processes.
  Hold one test open, request it again
  and check that only one copy runs. A different test can run.
  Interrupt the holder and check that a retry can acquire the
  lock. Source files remain editable.
- [ ] **Input hashes.** Detect edits while a test runs. Change
  a declared input during a run and identify the affected
  result. Repeat with unchanged inputs and confirm that every
  selected test still runs.
- [ ] **Local result history.** Keep unfinished runs in
  `.cache/` and completed runs in `.local/test-results/`.
  Finish two runs and interrupt a third. Check that both
  completed reports survive and the third cannot appear complete.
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
[guide]: ../../../../../knowledge/guides/development/test-runner.md
[scope]:
  ../../../../../knowledge/guides/development/test-runner.md#select-scenario-directories
[verify]:
  ../../../../../knowledge/guides/development/test-runner.md#verify-manifests
[native]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
