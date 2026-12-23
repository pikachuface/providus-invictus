---
status: in-review
---

# Organise work, knowledge and records (WI-0006)

Start with a work item or a pull request, understand the outcome
and follow a decision back to the evidence available at the time.

<details open>
<summary><strong>Contents</strong></summary>

- [Where we stand](#where-we-stand)
- [Agreed layout](#agreed-layout)
- [Check the result](#check-the-result)

</details>

## Where we stand

[PR #40][first] covers the [project organisation convention][rule]
and this work item. The migration is ready for review on
`documents/structure/WI-0006-separate-work-knowledge-records`.
Start at [Magnum Opus documents][entry]. Only the image path
changed in the root letter.

**Awaiting owner approval.** Start with [WI-0005][item] to see
what still needs testing. Then start with [PR #39][pr] to check
whether you can find the original decision and its evidence.

## Agreed layout

The [decision to build one offline report][decision] predates
the Trace layout change. Keeping that decision beside the item
lets several PRs refer to it without moving or copying it.

- [Work][work] keeps the current plan with the item. Its ID and
  path stay the same as its status changes.
- [Knowledge][knowledge] holds the guidance that applies today.
  Only `conventions/` and `.agent-instructions/` supply briefs.
- [Records][records] holds audits and selected PR summaries.
  Full discussions stay on GitHub. Raw diagnostics, sessions
  and [Trace cases][trace] stay private.

## Check the result

Local checks at `a716069` covered navigation and compilation.
The Trace results come from the review at `22c966a`.

- [x] Read [WI-0005][item] alone. The goal, implementation checks
  and pending 30-second trial with a human reader are visible.
- [x] Find [PR #39][pr] by number. Follow its result, limits and
  original decision. Follow the item back to the PR.
- [x] Find both WI-0002 drafts and both unattached
  `architect-examples` notes under [Open drafts][drafts].
- [x] Check local links, headings and the unchanged root image.
- [x] [Rebuild the briefs][build] offline. Compared with `1b16140`,
  the 11 briefs retained the same 48 source IDs, 213 assignments
  and example code. Source links resolved at the new paths.
  All 22 [compiler tests][tests] passed, including exclusion of
  drafts in both locations and historical records.

[first]: https://github.com/pikachuface/magnum-opus/pull/40
[rule]:
  ../../../../../knowledge/conventions/architecture/project-organisation.md
[entry]: ../../../../../README.md
[work]: ../../../../README.md
[knowledge]: ../../../../../knowledge/README.md
[records]: ../../../../../records/README.md
[item]: ../../agents/WI-0005-trace-agent-decisions/README.md
[decision]:
  ../../agents/WI-0005-trace-agent-decisions/history.md#the-offline-decision
[pr]: ../../../../../records/pull-requests/0039/README.md
[drafts]: ../../../../proposals/README.md#open-drafts
[trace]: ../../../../../../tools/agents/trace/README.md
[build]: ../../../../../knowledge/guides/development/agent-instructions.md
[tests]: ../../../../../../tests/agents/docs/
