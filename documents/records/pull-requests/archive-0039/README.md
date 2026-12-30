# Organise Trace by responsibility and mirror its tests (PR #39)

At the [reviewed revision][head], the tests mirror the layout of
Trace so you can find the checks for a change by its path.

<details open>
<summary><strong>Contents</strong></summary>

- [What changed](#what-changed)
- [Follow a selected line](#follow-a-selected-line)
- [What the checks covered](#what-the-checks-covered)

</details>

## What changed

[WI-0005][item] called for [one offline generator][decision]
to show how a code change came about. [PR #39][pr] made Trace
the first tool to use the [Python layout from PR #37][layout].
The runner and compiler kept their internal layouts. Trace
needed no shared framework.

Under `tools/agents/trace/`, `execution/` coordinates the work.
`models/` holds the rules and `adapters/` reads Git and files.
Command messages live in `views/feedback/`. The standalone HTML,
CSS and JavaScript stay together in `views/documents/`.

## Follow a selected line

A patch contains two hunks. You select just one changed line
in the first.

> *Will the report include the second hunk too?*

No. [`selected_hunk` in `models/diffs.py`][code] returns the
hunk containing the changed line. Follow the same directory
under `tests/agents/trace/` to [`models/test_diffs.py`][test].
`test_excludes_following_hunk` selects line 1 and checks that
the result equals the first hunk alone.

## What the checks covered

[PR #39][pr] reported these results at
`22c966a2730ea2a429b425bc7d901a0069c25f0a`.

- All **88 Trace tests** passed with the repository runner and
  Python discovery, including the 81 existing cases. The wider
  runs covered 109 project tests and 117 runner self-tests.
- Selected evidence from two synthetic Git repositories and
  both HTML examples matched `main` byte for byte. The Activity
  example was also compared in isolated Firefox profiles.
- Checks covered offline rendering, private file creation,
  symlink refusal, validation order and failure messages.

The [30-second trial with an unfamiliar human reader][trial]
remained open.

[head]:
  https://github.com/pikachuface/magnum-opus-archive/tree/22c966a2730ea2a429b425bc7d901a0069c25f0a/tools/agents/trace
[item]:
  ../../../work/items/development/agents/WI-0005-trace-agent-decisions/README.md
[decision]:
  ../../../work/items/development/agents/WI-0005-trace-agent-decisions/history.md#the-offline-decision
[pr]: https://github.com/pikachuface/magnum-opus-archive/pull/39
[layout]: https://github.com/pikachuface/magnum-opus-archive/pull/37
[code]:
  https://github.com/pikachuface/magnum-opus-archive/blob/22c966a2730ea2a429b425bc7d901a0069c25f0a/tools/agents/trace/models/diffs.py#L40-L49
[test]:
  https://github.com/pikachuface/magnum-opus-archive/blob/22c966a2730ea2a429b425bc7d901a0069c25f0a/tests/agents/trace/models/test_diffs.py#L8-L16
[trial]:
  ../../../work/items/development/agents/WI-0005-trace-agent-decisions/README.md#run-the-human-trial
