---
status: in-progress
---

# Trace agent decisions behind a code change (WI-0005)

Within **30 seconds** of opening a report, find who requested a
behaviour, who suggested the approach and who checked the result.

<details open>
<summary><strong>Contents</strong></summary>

- [Where we stand](#where-we-stand)
- [Run the human trial](#run-the-human-trial)
- [Keep the trial private](#keep-the-trial-private)
- [Acceptance criteria](#acceptance-criteria)
  - [Trace the VLAN fixture](#trace-the-vlan-fixture)
  - [Follow all five commits](#follow-all-five-commits)

</details>

## Where we stand

A commit shows what changed. The request, handoff and review can
each live in a different conversation. Trace brings the selected
evidence together in one HTML file you can open offline.

The independent design recheck cleared all blockers. The owner
[approved building one offline generator][decision].

Implementation checks passed in the working tree for the
[first report in PR #30][first] and the [four views in PR #31][views].
See [PR #39][layout] to find a Trace rule and its test together.

**The timed trial with an unfamiliar human reader is still pending.**
The [AI reviewer][proxy] saw a screenshot of the opening view.

## Run the human trial

Use the VLAN test fixture change in [PR #29][subject]
(`cf37222..314e5f6` in the archive). That PR implements WI-0004 and
supplies the example for this trial.

[Generate the private report][guide] and open it directly on
**Changes**.

- [ ] Ask an unfamiliar human reader about the VLAN test fixture
  change.
  Within **30 seconds** of opening the report, they correctly
  identify who requested the behaviour, who suggested the approach
  and who checked the result, without identifiers or coaching.

## Keep the trial private

Select permitted records explicitly before tracing relationships,
indexing or counting usage. Use existing evidence without new
telemetry or live services.

Keep the report, selected evidence and reviewed associations
private on this Linux workstation so you can regenerate the report.
No sharing, automatic backup, automatic deletion or full transcript
archives. Exclude hidden content, unrelated activity and credentials.
Keep private material out of Git. Use synthetic records in tests.

## Acceptance criteria

Use the [trial history](history.md) to check what the coordinator
could verify and what remained unknown.

### Trace the VLAN fixture

Link each handoff to the relevant diff and the evidence behind it.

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

### Follow all five commits

Show the same evidence from all five commits in PR #29 across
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

[decision]: history.md#the-offline-decision
[first]: history.md#the-first-report
[views]: history.md#all-four-views
[proxy]: history.md#the-timed-question
[layout]: ../../../../../records/pull-requests/archive-0039/README.md
[subject]: https://github.com/pikachuface/magnum-opus-archive/pull/29
[guide]: ../../../../../../tools/agents/trace/README.md
