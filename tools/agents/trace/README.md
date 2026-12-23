# Trace a reviewed change

Use Python 3.13.16 and local Git on Linux. Run from the repository
root. Open the resulting HTML directly in Firefox.

Try the [synthetic report][example] without a checkout of the
example project or any session files. If the directory already
exists, check that only your account can access it. `mkdir -p`
leaves existing permissions alone.

```sh
mkdir -p -m 700 .local/trace
python3 -m tools.agents.trace render \
  tests/agents/trace/report.json .local/trace/example.html
```

## Generate a private report

Keep the case and evidence in a private local directory with mode
`0700`. Keep the case file at `0600`. Git ignores `.local/`, but
that alone gives no privacy. Review passages, labels, identities,
timestamps and **the entire selected Git hunk** before inclusion.
Omit secrets, private reasoning, hidden instructions, unrelated
work, transport details and unnecessary environment data. The
tool checks the selection mechanically. It cannot decide which
text is safe to disclose.

```sh
python3 -m tools.agents.trace select \
  .local/trace/case.json .local/trace/evidence.json
python3 -m tools.agents.trace render \
  .local/trace/evidence.json .local/trace/report.html
```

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

Run `tests/run-tests.sh tests/agents/trace` for the synthetic
checks.

[example]: ../../../tests/agents/trace/report.json
