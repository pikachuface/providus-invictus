---
status: in-progress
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

The layout is agreed. The first PR covers this work item and
the [project organisation convention][organisation]. For now,
[start in `documents/`][today].

**Next** — Move the documents in a second PR and work through
one real change from both starting points. Keep the root README
as a letter and update only its image path.

## Agreed layout

The **planned** entry point is `documents/README.md`.

- **Work** — Save ideas in `work/ideas/` and current plans in
  `work/items/`. Keep each item’s ID and path stable as its
  status changes. File documentation drafts with the item or
  in `work/proposals/` when there’s no item yet.
- **Knowledge** — Maintain conventions, guides, reference,
  foot-guns and agent instructions under `knowledge/`. Compile
  only `conventions/` and `.agent-instructions/` within it.
- **Records** — Save audits in `records/audits/`. Add a summary
  under `records/pull-requests/` when the outcome, trade-offs or
  verification would otherwise be hard to find. Leave full
  discussions and reviews on GitHub.

A decision can predate the first PR and shape several others.
Record it alongside the work item as soon as it’s made. In each
relevant PR summary, link to that decision and say what the PR
implemented, changed or checked. A single PR can serve several
items.

Keep raw diagnostics, sessions and [Trace cases][trace] private.
Include only safe summaries and approved references. Say what
the evidence covers and what’s uncertain. Distinguish instructions
an agent received from a brief rebuilt later.

## Check the result

Use the worked example to check the migration.

- [ ] Read just the item overview. Identify the goal, progress,
  open decisions and next step.
- [ ] Start from the PR number. Find the result, verification
  limits and original decision. Follow the item back to the PR.
- [ ] Find both the WI-0002 drafts and the unattached
  `architect-examples` notes from one starting point.
- [ ] Check local links and the root image.
- [ ] [Rebuild the briefs][build] and compare role assignments,
  examples and source links before and after the move. Confirm
  that drafts and historical records stay out of the briefs.

[organisation]:
  ../../../../../knowledge/conventions/architecture/project-organisation.md
[today]: ../../../../../README.md
[trace]: ../../../../../../tools/agents/trace/README.md
[build]: ../../../../../knowledge/guides/development/agent-instructions.md
