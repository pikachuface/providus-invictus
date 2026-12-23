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
report. PR 1 checks passed in the working tree. The full report
and timed trial are pending.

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

Cover all five commits with the same evidence in **Changes**,
**Agents**, **Activity** and **Instructions**.

- [ ] Show the four verified child agents even when discovery
  misses them. Flag gaps and uncertain event order after replay.
- [ ] Distinguish sent assignments, received prompts, historical
  briefs, source conventions and later reconstructions. Mark
  omissions and redactions.
- [ ] Separate requested, configured and observed model and
  reasoning effort. Count each measurement for selected work
  once. Exclude synthetic samples and flag unattributed usage.
- [ ] Append the later traceability investigation and confirm
  identical usage for the selected work.
- [ ] Distinguish reported success, observed output, review and
  independent reruns. Show the revision, command, tests selected,
  how many ran, results and gaps. Zero tests give no coverage.
  A passing duplicate MAC test alone cannot identify which
  validation rule rejected the input.
- [ ] Open the file in Firefox with networking disabled and inputs
  unavailable. Test search, links and browser history. Expand a
  100,000-character brief at the matching instruction.
- [ ] Ask an unfamiliar reader about the VLAN test fixture change.
  Within **30 seconds** of opening the report, they correctly
  identify who requested the behaviour, who suggested the approach
  and who checked the result, without identifiers or coaching.

[guide]: ../../../../../../tools/agents/trace/README.md
