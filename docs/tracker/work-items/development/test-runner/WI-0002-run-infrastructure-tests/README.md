---
status: in-review
---

# Run infrastructure tests locally (WI-0002)

Run all project tests or select directories from either shell.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose what to run](#choose-what-to-run)
- [Verify the runner](#verify-the-runner)

</details>

## Choose what to run

Use Python 3.9 or later. Both `tests/run-tests.sh` and
`tests/run-tests.ps1` accept the same arguments. Select directories
under `tests/` using paths from the repository root.

| Arguments | Selection |
| --- | --- |
| None | All project tests under `tests/` |
| One or more directories | Each matching project test once |
| `--self-test` alone | Only the runner's own tests |

**Project runs** discover `unittest` cases in `test_*.py` files.
Skip `expected/`, `simulation/`, `__pycache__/` and `tests/results/`.
Read the latest report in `tests/results/overview.md`.

**Self-tests** live in `tests/test-runner/`. Run them with
`--self-test` alone. This preserves the project report.
Project runs skip this directory even when named explicitly.

An empty project run prints **NO TESTS** and exits with status 1.
Invalid arguments exit with status 2 before any tests run.

## Verify the runner

Use local examples to reproduce a missing test or a broken suite.

- [x] Discover nested Python tests and skip fixtures.
- [x] Run self-tests independently of project execution.
- [x] Show the failing file and keep subsequent results.
- [x] Match the terminal and Markdown reports.
- [x] Return a failing status when no project tests run.

**Deferred** — Run OpenTofu when the first infrastructure suite
needs it. Use simulated results until then.
