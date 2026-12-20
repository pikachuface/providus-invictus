**Potential pitfall.** In a disposable checkout of `a58abec`,
we changed `assertEqual(4, 4)` to `assertEqual(4, 5)` and restored
the original timestamp. The file size stayed the same.
Python 3.13.16 with `-B` ran the old bytecode and passed.
`-B` stops writes but still allows reads.

The [runner] loaded the changed test with a fresh cache and
reported the failure. Keep the [regression test] when changing
how suites are loaded.

[runner]: ../../../../../../tools/test-runner/__main__.py
[regression test]: ../../../../../../tests/test-runner/test_launch.py
