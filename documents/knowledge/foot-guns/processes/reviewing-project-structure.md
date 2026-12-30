# The tests pass. Where would you make the next change?

The diff shows you exactly where to look. It’s easy to miss
how much the folder structure hides.

<details open>
<summary><strong>Contents</strong></summary>

- [Predict both paths](#predict-both-paths)
  - [For example](#for-example)

</details>

## Predict both paths

Close the diff. Pick one small change. From the tree alone,
identify the responsibilities that share a folder. Predict
**the file you’d edit and the test you’d open**. Open both
to check your prediction.

If you guessed wrong, point out which responsibilities were
hard to tell apart. Suggest the smallest rename or grouping
that would help, then [check the matching test path][tools]
again. Any restructure is a separate decision.

### For example

You want to change the message the trace report shows in
**Activity** when zero tests ran.

> *Would I start in `activity.py` and `test_activity.py`?*

At `68ddfe6` in PR #31, [`tools/agents/trace/`][trace] mixes
validation, HTML rendering and browser assets.
[`activity.py`][validation] sounds like the screen, but it
validates annotations.

- [`tools/agents/trace/views.py`][display] displays
  “No test coverage”.
- [`tests/agents/trace/test_views.py`][test] checks that
  Activity shows those words.

[tools]: ../../conventions/python-tools.md#find-the-module-and-its-test
[trace]: https://github.com/pikachuface/magnum-opus-archive/tree/68ddfe6aecc15600f5da6511ca1d07842f74d734/tools/agents/trace
[validation]: https://github.com/pikachuface/magnum-opus-archive/blob/68ddfe6aecc15600f5da6511ca1d07842f74d734/tools/agents/trace/activity.py#L97-L104
[display]: https://github.com/pikachuface/magnum-opus-archive/blob/68ddfe6aecc15600f5da6511ca1d07842f74d734/tools/agents/trace/views.py#L28-L37
[test]: https://github.com/pikachuface/magnum-opus-archive/blob/68ddfe6aecc15600f5da6511ca1d07842f74d734/tests/agents/trace/test_views.py#L59-L78
