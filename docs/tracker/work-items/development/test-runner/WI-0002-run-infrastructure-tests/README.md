---
status: in-progress
---

# Run infrastructure tests locally (WI-0002)

Run all project tests or select directories from either shell.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose what to run](#choose-what-to-run)
- [Verify the runner](#verify-the-runner)

</details>

## Choose what to run

Use the same arguments with `tests/run-tests.sh` and
`tests/run-tests.ps1`. Paths start at the repository root.

| Arguments | Selection |
| --- | --- |
| None | All project tests under `tests/` |
| One or more directories | Each matching project test once |
| `--self-test` alone | Only the runner's own tests |

Reserve `tests/test-runner/` for **self-tests**. Skip it even
when a project run names that directory explicitly.

## Verify the runner

Use local examples to reproduce a missing test or a broken suite.

- [ ] Discover nested Python tests and skip fixtures.
- [ ] Run self-tests independently of project execution.
- [ ] Show the failing file and keep subsequent results.
- [ ] Match the terminal and Markdown reports.
- [ ] Return a failing status when no project tests run.

**Deferred** — Run OpenTofu when the first infrastructure suite
needs it. Use simulated results until then.
