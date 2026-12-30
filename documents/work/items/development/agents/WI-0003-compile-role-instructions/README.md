---
status: closed
---

# Compile instructions for each agent role (WI-0003)

Edit a rule once and see exactly which roles receive it.

On 30 December 2026 the owner approved removing our copy of the
[shared rules][rules] and the brief compiler. Both now live in a
private repository with the two drafts about architect examples.
The owner’s review of the briefs continues there.

<details open>
<summary><strong>Contents</strong></summary>

- [Scope](#scope)
- [Review](#review)

</details>

## Scope

The local compiler used AI-Rulez to select instructions for
**11 briefs**, one per role. It kept facts, draft proposals and
individual work requests separate. Starting agents was a
separate step.

## Review

- [x] Add a document and change its roles without editing TOML.
- [x] Give each architect its own guide and omit coding examples.
- [x] Report missing, unknown or duplicate targets by source path.
- [x] Keep source links and examples while removing Contents lists.
- [x] Preserve previous briefs when an input directory is missing.
- [x] Report invalid filenames, YAML and broken local links.
- [x] Give both architects the verification handoff.

[rules]: ../../../../../knowledge/conventions/README.md
