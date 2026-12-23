---
status: in-review
---

# Compile instructions for each agent role (WI-0003)

Edit a rule once and see exactly which roles receive it.

<details open>
<summary><strong>Contents</strong></summary>

- [Scope](#scope)
- [Review](#review)

</details>

## Scope

Use AI-Rulez to select local instructions for **11 briefs**, one
per role. Keep facts, draft proposals and individual work requests
separate. Starting agents remains a separate step.

## Review

[Rebuild the briefs][guide] and [check each one][check] against
its sources.

- [x] Add a document and change its roles without editing TOML.
- [x] Give each architect its own guide and omit coding examples.
- [x] Report missing, unknown or duplicate targets by source path.
- [x] Keep source links and examples while removing Contents lists.
- [x] Preserve previous briefs when an input directory is missing.
- [x] Report invalid filenames, YAML and broken local links.
- [x] Give both architects the verification handoff.
- [ ] Have the owner review all 11 briefs and approve the role
      assignments.

[guide]: ../../../../../knowledge/guides/development/agent-instructions.md
[check]:
 ../../../../../knowledge/guides/development/agent-instructions.md#check-a-brief
