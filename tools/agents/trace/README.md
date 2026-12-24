# Trace a reviewed change

On Linux, use `/bin/sh` and Python 3.13.16 as `python3` on your
`PATH`. Selection also needs local Git. Run these examples from
the Trace checkout root. Open the HTML directly in Firefox.

Run `./bin/trace --help` or `./bin/trace -h` for both commands.
The launcher loads Trace from its own checkout and ignores
`PYTHONPATH`. From the checkout root you can still use
`python3 -m tools.agents.trace` in place of `./bin/trace`.

Try the [synthetic report][example] without a checkout of the
example project or any session files. If the directory already
exists, check that only your account can access it. `mkdir -p`
leaves existing permissions alone.

```sh
mkdir -p -m 700 .local/trace
./bin/trace render \
  tests/components/tools/agents/trace/fixtures/report.json \
  .local/trace/example.html
```

## Generate a private report

For a review of this checkout, the commands below use the
private `.local/trace` directory you created above. Keep its mode
at `0700` and the case file at `0600`.

This checkout's `.gitignore` covers `.local/` at its root.
In another repository, `git add` can stage files in `.local/`
even at `0600`. Keep the case, session files, evidence and HTML
report in a private directory **outside that working tree**.
Use absolute paths for all four.

Review passages, labels, identities, timestamps and **the entire
selected Git hunk** before inclusion.
Omit secrets, private reasoning, hidden instructions, unrelated
work, transport details and unnecessary environment data. The
tool checks the selection mechanically. It cannot decide which
text is safe to disclose.

```sh
./bin/trace select \
  .local/trace/case.json .local/trace/evidence.json
./bin/trace render \
  .local/trace/evidence.json .local/trace/report.html
```

To select changes in another repository, run the launcher by
its full path from that repository's root. Both commands resolve
relative arguments from your working directory. Session paths
in the case stay relative to the case file.

Each command creates a new file at `0600`. **Keep the evidence**
to regenerate the HTML with `render` alone. Choose a fresh output
name. Rendering needs neither Git nor the original sessions. The
tool never shares, backs up or deletes your files.

## Prepare the case

Start from the [example][example]. Use UTF-8 JSON. Keep the
display order you want, with the most relevant change first.
Order alone establishes no chronology.

1. Supply a title, repository label, full lowercase SHA-1 commit
   IDs for `base` and `head`, and at least one coverage limitation.
   Record omissions, uncertain ordering and unresolved references.
2. In each session, add `source`, an absolute JSONL path or one
   relative to the case file. Omit it for a session with no source.
   Use a unique alias for `id`, a verified native identity for
   `thread`, and its parent's alias or `null` for `parent`.
   Explain your verification in `mapping` and selection gaps in
   `coverage`. Each resolved source path must have one thread.
   Selection checks `thread_id` where present on selected records.
   It never discovers sessions or checks unselected metadata.
3. In each observation, omit `observed` and replace `text_sha256` with
   `record_sha256`. Use the lowercase SHA-256 of exactly one raw
   JSONL line without its LF or CRLF. Count physical lines from 1.
   Only use original fingerprints you have permission to record.
   For visible passages, omit `timestamp` to use the record time.
4. Omit `parent`, `diff` and `diff_sha256` from each change. Set
   `revision` to a full single-parent commit ID after the base and
   on the way to the head. Set `path` relative to the repository
   root. Choose a changed `line` on side `new` (addition) or `old`
   (deletion).
   The report includes that UTF-8 hunk against the commit's parent
   with three lines of context. A new file can be one large hunk.
   Use separate changes for different files or findings.
5. Set `"reviewed": true` at the top level only after reviewing
   all selections and associations, including reconstructions.

### Choose passages

Use one observation per passage. Give each a unique `id`.
For `origin`, use the first observation's ID for every copy of
the same event, including the first observation itself. Describe
the evidence in `kind`, for example `message received` or
`observed output`. Choose `original`, `mirrored`,
`reconstructed` or `uncertain` for `provenance`.

For Codex `response_item` records, copy a **contiguous, exact**
passage from one permitted field into `text`. Set `focus` to a
unique substring to highlight, or use an empty string.

| Payload type | Permitted field |
| --- | --- |
| `message` | One `content` item's `text` |
| `custom_tool_call` | `input` for `apply_patch` or `exec` |
| `function_call_output` | `output` |

Use `disclosure` to indicate what the reader can see.

- **excerpt** or **redacted** retains only the selected passage.
  Use short passages for tools. An edit must omit part of the
  input. Tool text is never executed.
- **complete** requires a whole single-part message, either
  `user` with `input_text` or `assistant` with `output_text`.
- **withheld** retains the locator alone. Use empty strings for
  `text` and `focus`.
- **unavailable** also uses empty strings. Set `line` to `null`
  and omit `record_sha256`.

For withheld and unavailable observations, omit `timestamp` in
the case or set it to `null`. Retained evidence always includes
`"timestamp": null` for these records. Both commands reject
non-null timestamps for them.

Only selected lines are decoded. The retained report replaces the
original fingerprint with one of the passage, or `null` when no
text is available. Source paths stay in the case. Rendering
checks both the passage and diff fingerprints for accidental
changes and verifies that the selected line changed. The diff
fingerprint covers the revision, parent, path, side, line and
hunk together. Moving to another change in the same hunk
requires a new selection.

`kind` is the case author's description. Selection derives
`observed` from the record as `user message`, `assistant message`,
`exec input`, `apply_patch input` or `tool output`. Withheld and
unavailable evidence has `observed` set to `null`. Omit hidden
messages and content with uncertain visibility.

### Associate evidence with changes

For each link, name the supporting `observation` by ID. Include
a short `label`, the `reviewer` who checked the association and
the remaining `uncertainty`. Choose `explicit` for a direct
reference, `reviewed` for an interpretation or `unknown` for an
unresolved relationship. Link each observation once per change.
Link copies too if you want to show their individual locations.
Keep conflicting accounts visible.

A session records a message. The role alone cannot establish
who wrote or approved it. Attribute an edit only with matching
evidence or a labelled reviewed association. A command request
does not establish success. Record the reviewer's conclusion
separately from owner approval.

Link changes to observations with source text or an explicit
gap. Turn settings and usage belong in **Agents** and cannot
serve as direct change evidence or carry an `order` annotation.

## Explore selected activity

The [activity example][activity] shows the retained fields.
Use the same commands as above. All additions are optional.
Keep the observations in the order you want to present them.
The case author supplies the annotations below. Selection
checks their structure and specific source facts.

### Instructions and order

Use `instruction` on a message. Give a brief and task from one
record separate IDs, the same line, fingerprint and origin.
Keep a missing sent assignment as `sent` with `unavailable`
disclosure. For reconstructed material, always use the instruction
label `reconstruction`, even when the text is withheld or missing.
A received message alone cannot prove who sent it.

| Instruction | Source for visible text |
| --- | --- |
| `sent` | Assistant message or selected `exec` input |
| `received`, `historical brief` | User message |
| `source convention` | Message with a pinned convention |
| `reconstruction` | Message with reconstructed provenance |

To compare an instruction with a convention, add `convention`
with `revision`, `path` and `passage`. Selection checks for the
exact passage in both the permitted text and that Git blob.
This establishes a text match. It cannot establish motivation.

A line locates a record in its source. For reconstructed
history it may only identify the replay position. Add an
`order` only with independent evidence. For example, use
`{"after": "request", "basis": "The reply quotes the request."}`.
The earlier ID must be selected. Circular claims are rejected.

### Checks

Add one reviewed `check` per observation. Give the `revision`
or working-tree qualification, `command`, `tests` selected,
execution `count`, `result` and remaining `gaps`. Use strings
except for the count, a non-negative integer. Use `null` for
unknown commands, tests or counts. Zero means no coverage.

- `claim` records a result reported in a message.
- `review` records a static review in a message. Use null count.
- `output` and `rerun` require observed tool output. Use `rerun`
  only when you verified an independent run.

The tool checks the record type. You interpret the command,
counts, scope and outcome. Preserve conflicting accounts.

### Settings and token usage

A session may include `requested` and `configured`, each with
`model`, `effort` and a reviewed `basis`. Use `null` for unknown
values. Keep the requested settings and snapshot separate.

For native metadata, select a line and fingerprint as usual.
Set `disclosure` to `excerpt`, leave `text` and `focus` empty,
and add one of these selectors.

- `"turn": true` reads only model and effort from `turn_context`
  alongside the usual locator and timestamp.
- `"usage": {"previous": null, "basis": "Baseline only."}`
  selects an `event_msg` token count without attributing it.
- `"usage": {"previous": "baseline", "basis": "Selected run only."}`
  asserts that the interval since that observation belongs
  entirely to selected work in the original thread.

**Verify the interval yourself.** If it includes excluded work
or its scope is uncertain, use null for `previous` and explain
why. Selection never inspects skipped records for context.

The generator reads `total_tokens` from `total_token_usage` and
`last_token_usage` under `payload.info`. It counts only the last
measurement when adjacent selected original samples in the
same session have compatible positive counters and the increase
matches that measurement. It checks in source order. Copies,
synthetic samples, resets, repeated totals and unmatched spans
stay unattributed. If several session aliases supply original
measurements for one thread, all its intervals stay unattributed.
Their line numbers cannot establish a shared order. Hidden
metadata, including flags on individual counters, fails selection.
Rendering rechecks the calculation.

The retained `usage` object adds `total`, `last`, `counted` and
`reason`. A null `counted` means unattributed. Individual samples
do not establish total PR consumption or cost.

## Run the Trace tests

Run all synthetic Trace tests from the repository root.

```sh
./bin/run-tests tests/components/tools/agents/trace
```

For a subset, append each directory below to
`tests/components/tools/agents/trace/`. Pass each full path as
a separate argument. The replacements for `evidence` and
`selection` also run related tests.

| Old directory | New directories |
| --- | --- |
| `evidence` | `models`, `execution` |
| `selection` | `adapters`, `models`, `execution` |
| `rendering` | `views/documents` |

### For example

You’re changing how the report restores the selected diff when
you clear the search box. Edit [`views/documents/report.js`][script]
and check [`test_report.py`][filter] in the matching test directory.
The filter simulation needs Node.js.

```sh
./bin/run-tests tests/components/tools/agents/trace/views/documents
```

[example]:
  ../../../tests/components/tools/agents/trace/fixtures/report.json
[activity]:
  ../../../tests/components/tools/agents/trace/fixtures/activity.json
[script]: views/documents/report.js
[filter]:
  ../../../tests/components/tools/agents/trace/views/documents/test_report.py
