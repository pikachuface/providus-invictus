---
status: in-progress
---

# Trace agent decisions behind a code change (WI-0005)

Within **30 seconds** of opening a report, find who requested a
behaviour, who suggested the approach and who checked the result.

<details open>
<summary><strong>Contents</strong></summary>

- [Agreed scope](#agreed-scope)
- [PR 1 — Trace the VLAN fixture](#pr-1--trace-the-vlan-fixture)
- [PR 2 — Complete the trial](#pr-2--complete-the-trial)

</details>

## Agreed scope

A commit shows what changed. The request, handoff and review can
each live in a different conversation.

The independent design recheck cleared all blockers. The owner
approved building one offline generator for a self-contained HTML
report. Implementation checks passed in the working tree for
[PR 1 (#30)][first] and PR 2. **The timed trial with an unfamiliar
human reader is still pending.**

Use PR #29 (`cf37222..314e5f6`) for the private trial. Select
permitted records explicitly before tracing relationships,
indexing or counting usage. Use existing evidence without new
telemetry or live services.

Keep the report, selected evidence and reviewed associations
private on this Linux workstation so you can regenerate the report.
No sharing, automatic backup, automatic deletion or full transcript
archives. Exclude hidden content, unrelated activity and credentials.
Keep private material out of Git. Use synthetic records in tests.

## PR 1 — Trace the VLAN fixture

[Generate the report][guide] and open it directly on **Changes**.
Link each handoff to the relevant diff and the evidence behind it.

The coordinator independently checked the private report against
the original and revised Git hunks. It covered **five changes and
14 observations**, with explicit limits on coverage. The findings
were distinct, with the editor’s patch and review recorded.

- [x] Compare the inline HCL in `002c749` with the `lease_macs`
  fixture shared by both MAC tests in `6dd9b9b`. Show the
  reviewer’s request for a test with two distinct valid MACs
  separately from the coordinator’s suggestion to use a fixture.
- [x] Attribute the required DHCP checks separately. Show who
  rechecked `314e5f6`, what they reviewed and what they concluded.
  Keep owner approval separate.
- [x] Identify the editor only with corroborating edit evidence
  or an explicitly reviewed attribution. A commit alone leaves
  the editor unknown.
- [x] Group copies under one origin. Distinguish direct references
  from reviewed interpretations. Show conflicts and leave
  unsupported motives unknown.
- [x] Reject changes inside a selected range. Append the later
  traceability investigation and confirm identical selected
  evidence, HTML, links and search results.
- [x] Feed in malformed records and hostile markup. Check that
  excluded text never reaches files, indexes or diagnostics,
  markup stays inert and the report makes no external requests.

Synthetic tests covered copied origins, changed and malformed
records and hidden messages. In Firefox offline, the private file
passed checks for Back, Forward, empty results and restoring the
filter. Hostile synthetic text stayed inert with zero resource
requests. The highlight was visible at 112,000 characters.

## PR 2 — Complete the trial

The coordinator checked **11 selected changes across all five
commits** in PR #29. [Explore the same evidence][guide] in
**Changes**, **Agents**, **Activity** and **Instructions**.

- [x] Show the four verified child agents even when discovery
  misses them. Flag gaps and uncertain event order after replay.
- [x] Distinguish sent assignments, received prompts, historical
  briefs, source conventions and later reconstructions. Mark
  omissions and redactions.
- [x] Separate requested, configured and observed model and
  reasoning effort. Count each measurement for selected work
  once. Exclude synthetic samples and flag unattributed usage.
- [x] Append the later traceability investigation and confirm
  identical usage for the selected work.
- [x] Distinguish reported success, observed output, review and
  independent reruns. Show the revision, command, tests selected,
  how many ran, results and gaps. Zero tests give no coverage.
  A passing duplicate MAC test alone cannot identify which
  validation rule rejected the input.
- [x] Open the file in Firefox with networking disabled and inputs
  unavailable. Test search, links and browser history. Expand a
  100,000-character brief at the matching instruction.

The report showed observed settings for all four child agents.
It marked sent assignments and requested settings as unavailable
and flagged uncertain event order in the coordinator’s replayed
history. Convention passages matched both the pinned Git revision
and the original text the agents received.

Token counts matched for all five selected intervals and stayed
unchanged after later activity was appended. The report gave no
total cost. It distinguished claims, observed execution, review
rechecks and an independent rerun.

With only the HTML file available in isolated Firefox, the
coordinator verified all four views, search, every internal link
and browser history. A 106,136-character historical excerpt opened
at the matching instruction.

**AI proxy only** — A fresh reviewer agent saw only the question
and an unedited image of the opening Firefox viewport and identified
all three roles **2.8 seconds** after the image became available.

- [ ] Ask an unfamiliar human reader about the VLAN test fixture
  change.
  Within **30 seconds** of opening the report, they correctly
  identify who requested the behaviour, who suggested the approach
  and who checked the result, without identifiers or coaching.

[guide]: ../../../../../../tools/agents/trace/README.md
[first]: https://github.com/pikachuface/magnum-opus/pull/30
