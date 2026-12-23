**Potential pitfall.** We changed `assertEqual(4, 4)` to
`assertEqual(4, 5)`, but the test still passed on Python 3.13.16
with `-B`.

We’d restored the original modification time and the file size
hadn’t changed. Python checks both values to decide whether to
reuse timestamp-based bytecode. `-B` stops writes but still
allows reads, so Python ran the old assertion.

Use a fresh bytecode cache for test imports on each run.
The runner then reported `AssertionError: 4 != 5`.

Proposed destination
`documents/knowledge/foot-guns/technologies/python-bytecode.md`
