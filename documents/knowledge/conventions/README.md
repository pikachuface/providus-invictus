---
audience: [librarian, reviewer]
---

# Conventions

Find the rules for Magnum Opus and decide where a new one belongs.

<details open>
<summary><strong>Contents</strong></summary>

- [Current rules](#current-rules)
- [Where new rules belong](#where-new-rules-belong)
- [Build an agent brief](#build-an-agent-brief)

</details>

## Current rules

The shared rules live in [Arcanum Machinarum][shared], a private
repository. Its `read-brief` command reads this project’s
[`.config/arcanum.toml`][profile] to select the `infrastructure`
profile.

Earlier commits still contain the shared rules. To publish this
project, start a new repository from the current files.

Only the [Python tool layout](python-tools.md) and
[test manifests][manifests] are specific to Magnum Opus.

## Where new rules belong

| Who needs it? | Where it goes |
| --- | --- |
| Every project | [`core/`][core] |
| Infrastructure projects | [`profiles/infrastructure/`][infra] |
| Only Magnum Opus | `documents/knowledge/conventions/` here |

## Build an agent brief

In your Arcanum Machinarum checkout, [build the briefs][build]
for the `infrastructure` profile. Then read
`.cache/agents/infrastructure/<role>.md` in that checkout.

The briefs omit both project rules. Include the relevant ones
in the assignment.

[shared]: https://github.com/pikachuface/arcanum-machinarum
[profile]: ../../../.config/arcanum.toml
[manifests]: ../guides/development/test-runner.md#write-a-manifest
[core]:
  https://github.com/pikachuface/arcanum-machinarum/blob/main/core/README.md
[infra]:
  https://github.com/pikachuface/arcanum-machinarum/tree/main/profiles/infrastructure/
[build]:
  https://github.com/pikachuface/arcanum-machinarum/blob/main/guides/compile-briefs.md#build-the-briefs
