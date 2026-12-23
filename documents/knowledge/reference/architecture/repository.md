---
audience: [architect, librarian, reviewer]
---

# Repository layout

Find the files you can change today and see where future work fits.

<details open>
<summary><strong>Contents</strong></summary>

- [Repository root](#repository-root)
- [Infrastructure](#infrastructure)
- [Projects](#projects)
- [Secrets](#secrets)
- [Development tools](#development-tools)

</details>

## Repository root

These paths exist in the repository. **Planned** examples below
show where future files would go.

| What do you need? | Start here |
| --- | --- |
| The story behind Magnum Opus | [README.md][story] |
| Guides, decisions and work items | [documents/][docs] |
| The home network configuration | [infrastructure/][infra] |
| Encrypted settings | [secrets/][secrets] |
| Command launchers | [bin/][bin] |
| Shared utilities | [tools/][utilities] |
| Test suites | [tests/][tests] |
| Tool versions | [.config/mise.toml][tools] |

## Infrastructure

Start with the system and site. The [home network][home] keeps
its VLAN definitions alongside the tools that use them.

```text
infrastructure/network/sites/home/
├── open-tofu/
│   └── router-os/
└── vlans/
```

- [VLAN manifests][vlans] describe the networks and their devices.
- [RouterOS configuration][router] selects the manifests to use.

**Planned systems** follow the same [placement principles][layout].
Keep them independently deployable.

| Directory under `infrastructure/` | Configuration |
| --- | --- |
| `proxmox-server/` | Ansible and OpenTofu |
| `personal-workstation/` | NixOS and Home Manager |

## Projects

Keep an application’s code, configuration and tests together.
For an application developed elsewhere, keep only the hosting
configuration here.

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

## Secrets

Follow the [SOPS encryption rules][sops] and keep decryption
keys outside Git. Ordinary settings stay with the component.

Mirror the component’s path only where it needs secrets.
The ISP file is `secrets/infrastructure/network/isp.enc.yaml`.
Check the [ignore rules][ignore] before adding another location.

## Development tools

Use [mise][tools] for the tools shared across the repository.
Projects own their dependencies and build instructions.

From the repository root, use the launchers in [`bin/`][bin].

| Launcher | Guide |
| --- | --- |
| `./bin/run-tests` | [Run local tests][guide] |
| `./bin/compile-briefs` | [Compile role instructions][briefs] |
| `./bin/trace` | [Trace a reviewed change][trace] |

[`tests/run-tests.sh`][launcher] starts the same [runner][runner].
It looks for project tests under [`tests/`][tests] and runs its
[self-tests][self] separately.

**Planned locations**

- `justfile` — common commands
- `.github/` — automation

Keep runtime data and backups outside Git.

[story]: ../../../../README.md
[docs]: ../../../README.md
[infra]: ../../../../infrastructure/
[secrets]: ../../../../secrets/
[tools]: ../../../../.config/mise.toml
[bin]: ../../../../bin/
[utilities]: ../../../../tools/
[tests]: ../../../../tests/
[launcher]: ../../../../tests/run-tests.sh
[runner]: ../../../../tools/test-runner/
[self]: ../../../../tests/test-runner/
[guide]: ../../guides/development/test-runner.md
[briefs]: ../../guides/development/agent-instructions.md
[trace]: ../../../../tools/agents/trace/README.md
[home]: ../../../../infrastructure/network/sites/home/
[vlans]: ../../../../infrastructure/network/sites/home/vlans/
[router]:
  ../../../../infrastructure/network/sites/home/open-tofu/router-os/
[layout]: ../../conventions/architecture/project-organisation.md
[sops]: ../../../../.sops.yaml
[ignore]: ../../../../.gitignore
