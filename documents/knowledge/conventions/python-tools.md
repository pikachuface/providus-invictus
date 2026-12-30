---
audience: [coordinator, architect, developer, reviewer]
---

# Python repository tools

Learn one tool’s layout and you can find the code and tests
for a similar change in another.

<details open>
<summary><strong>Contents</strong></summary>

- [Follow a command](#follow-a-command)
- [Choose a view](#choose-a-view)
- [Find the module and its test](#find-the-module-and-its-test)
- [Decide what to share](#decide-what-to-share)

</details>

> [!NOTE]
> [Trace][trace] and the [test runner][runner] have launchers in
> `bin/`. Trace uses the layout below. The same layout is
> **planned** for the test runner.

## Follow a command

Use the **same relative path for the same responsibility** in
each maintained Python tool.

Give each command a short shell launcher at `bin/<command>`.
When you run `./bin/run-tests` or `./bin/trace render …`, the
launcher passes your arguments to Python and returns its exit code.

Under `tools/<tool>/`, the Python entry point (`__main__.py`)
connects the dependencies. `command.py` interprets the arguments,
selects an operation and maps its outcome to an exit code.

Use a lightweight form of Model–View–Presenter (MVP).
The workflow in `execution/` acts as the presenter.

| Path | Responsibility |
| --- | --- |
| `execution/` | Coordinate the work and update the views. |
| `models/` | Own state, calculations, behaviour and rules. |
| `adapters/` | Work with files, Git, subprocesses or `unittest`. |
| `views/` | Collect requests and present results. |

You should be able to run the model without a view, workflow or
external system. Replace the interface and the rules stay put.

Omit unused directories. Plain functions are enough. The layout
requires no separate presenter layer, classes, dependency injection
framework or project template.

## Choose a view

All three views can use a terminal. Choose by what the reader
needs to do.

- **`views/feedback/`** answers the caller. Show where the runner
  looked for tests and suggest what to try next.
- **`views/screens/`** shows something you watch or navigate.
  Update a live progress display as each test finishes.
- **`views/documents/`** prepares a finished result you can keep,
  such as a Markdown report.

A screen can remember the selected row and calculate how many
columns fit. If you ask to rerun a test, the screen passes your
request to the workflow. The model counts the tests and
determines their outcomes.

## Find the module and its test

Mirror `tools/<tool>/` under `tests/components/` and name the
test file `test_<module>.py`. Check the launcher too when a
change affects what the shell receives.

### For example

You select a directory with no component tests. The runner prints
`ZERO TESTS`, records `NO TESTS` in the report and exits with
status `1`.

> *Where would I change the advice printed after an empty run?*

In the planned runner layout, you’d edit
`views/feedback/empty_selection.py`. The rule that a run with
zero executed tests fails belongs in `models/outcome.py`. If you
add a success percentage, calculate it in `models/summary.py`.

To change **when** to publish the report, edit
`execution/project.py`. The document view formats the report
and the file adapter writes it.

Trace also deals with test counts. Its Activity section can
show zero tests, but a negative count is invalid. Before opening
the diff, predict the module and test for that rule.
Look under `models/` in both tools.

```text
tools/test-runner/models/outcome.py
tests/components/tools/test-runner/models/test_outcome.py

tools/agents/trace/models/activity.py
tests/components/tools/agents/trace/models/test_activity.py
```

To reword *No test coverage* beside a zero count in the HTML
report, edit `views/documents/activity.py`.

## Decide what to share

The layout requires **no shared runtime**. Prefer local rules
and keep each tool independent of the others’ internals.

The runner decides whether a run passed. Trace can record that
a command succeeded even though it ran zero tests. Each tool
has its own reason to care about that zero.

If two tools need the same behaviour to change together,
consider sharing a small helper.

[runner]: ../guides/development/test-runner.md
[trace]: ../../../tools/agents/trace/README.md
