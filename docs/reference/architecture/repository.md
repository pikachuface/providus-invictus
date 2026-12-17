---
audience: [architect, librarian, reviewer]
---

# Repository layout

Use this **target layout** to decide where a change belongs.

<details open>
<summary><strong>Contents</strong></summary>

- [Repository root](#repository-root)
- [Infrastructure](#infrastructure)
- [Projects](#projects)
- [Secrets](#secrets)
- [Development tools](#development-tools)

</details>

## Repository root

Choose where to start based on what you need to do.

> [!NOTE]
> Some paths are planned. Create them when they have files to hold.

```text
magnum-opus/
├── .config/
├── .github/
├── docs/
├── infrastructure/
├── projects/
├── secrets/
├── tools/
├── .gitignore
├── .sops.yaml
├── justfile
└── README.md
```

| Reader | Start here | Purpose |
| --- | --- | --- |
| Visitor | `README.md` | Explore the portfolio. |
| Maintainer | [Documentation](../../README.md) | Find a task. |
| Agent | [Agent guides](../../.agents/README.md) | Find the rules for a role. |

## Infrastructure

Organise by **system**, then tool.

```text
infrastructure/
├── network/
│   └── sites/
│       └── home/
│           ├── open-tofu/
│           │   └── router-os/
│           └── vlans/
├── proxmox-server/
│   ├── ansible/
│   └── open-tofu/
└── personal-workstation/
    ├── nixos/
    └── home-manager/
```

Keep systems independently deployable. Desktop changes shouldn’t
affect routers or servers.

## Projects

Keep tests alongside code.

**Planned AI project**

```text
projects/ai/
├── agents/
├── applications/
│   └── orchestrator/
│       ├── src/
│       ├── tests/
│       ├── configuration/
│       └── deployment/
├── rules/
├── workflows/
└── tests/
```

- **Application tests** — individual components
- **Project tests** — component interactions
- **External applications** — hosting configuration here,
  source elsewhere

## Secrets

Mirror a component’s path only when it needs secrets.

```text
secrets/
├── infrastructure/
│   └── network/
│       └── isp.enc.yaml
└── projects/
    └── ai/
        └── applications/
            └── orchestrator/
                └── credentials.enc.yaml
```

- Encrypt with **SOPS**.
- Keep decryption keys outside Git.
- Leave ordinary settings with components.

## Development tools

Share tools when projects share tasks.

- `.config/` — settings and version pins
- `tools/` — reusable utilities
- `justfile` — common commands
- `.github/` — automation

Projects own dependencies and build instructions. Keep runtime
data and backups outside the repository.
