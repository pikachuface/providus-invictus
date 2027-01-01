# Repository layout

Find the files you can change today and see where future work fits.

<details open>
<summary><strong>Contents</strong></summary>

- [Repository root](#repository-root)
- [Infrastructure](#infrastructure)
- [Projects](#projects)
- [Secrets](#secrets)
- [Development tools](#development-tools)
- [Test suites](#test-suites)

</details>

## Repository root

These paths exist in the repository. **Planned** examples below
show where future files would go.

| What do you need? | Start here |
| --- | --- |
| Work, knowledge and records | [documents/][docs] |
| Infrastructure configuration | [infrastructure/][infra] |
| Encrypted settings | [secrets/][secrets] |
| Command launchers | [bin/][bin] |
| Shared utilities | [tools/][utilities] |
| [Test suites](#test-suites) | [tests/][tests] |
| Tool versions | [.config/mise.toml][tools] |
| [Shared rules][layout] profile | [.config/arcanum.toml][profile] |

## Infrastructure

Start with the system and site. The [home network][home] keeps
its VLAN definitions alongside the tools that use them.

```text
infrastructure/network/sites/home/
├── names.yaml
├── open-tofu/
│   └── router-os/
└── vlans/
```

- [VLAN manifests][vlans] describe the networks and their devices.
- [RouterOS configuration][router] selects the manifests to use.

[`backup/open-tofu/`][storage] defines the Backblaze bucket and key.

Keep each system independently deployable.

| Directory under `infrastructure/` | Configuration |
| --- | --- |
| `proxmox-server/` (planned) | Ansible and OpenTofu |
| [`personal-workstation/`][workstation] | Docker services. NixOS and Home Manager are planned. |

**Planned description of the home**

```text
documents/knowledge/reference/sites/home/
├── machines/
├── networking/
├── storage/
└── topology/
    ├── physical.md  # which cables connect which devices
    └── logical.md   # the networks those devices use
```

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
Under `secrets/infrastructure/network/`, `isp.enc.yaml` holds the
values and [`.templates/isp.yaml`][isp-template] holds the public
descriptions. The [secret manager][manager] compares the two to
show what’s missing.
Check the [ignore rules][ignore] before adding another location.

## Development tools

Use [mise][tools] for the tools shared across the repository.
Projects own their dependencies and build instructions.

From the repository root, use the launchers in [`bin/`][bin].

| Launcher | Guide |
| --- | --- |
| `./bin/backup` | [Back up and restore `.local/state/`][backup] |
| `./bin/run-tests` | [Run local tests][guide] |
| `./bin/secrets` | [Browse and edit secrets in the terminal][manager-guide] |
| `./bin/service` | [Workstation services][workstation] |
| `./bin/trace` | [Trace a reviewed change][trace] |

**Planned locations**

- `justfile` — common commands
- `.github/` — automation

Keep runtime data and backups outside Git.

## Test suites

`./bin/run-tests` and [`./tests/run-tests.sh`][launcher] start
the same [runner][runner]. See [Run local tests][guide] for
directory selection and report locations.

- [Component tests][components] mirror the code they check.
  The default run covers backup, the secret manager, services,
  Trace and the lab.
- [Runner self-tests][self] follow the same layout. Run them
  separately with `--self-test` so you can check the runner
  even when a component fails to import.
- [Scenarios][scenarios] check observable behaviour. The lab
  can start a KVM guest, so only `--scenarios` selects them.

The [decision in WI-0008][decision] keeps that choice independent
of where the files live. [Native OpenTofu tests][native] stay
with the router configuration and run separately.

[docs]: ../../../README.md
[infra]: ../../../../infrastructure/
[backup]: ../../../../infrastructure/backup/README.md
[workstation]: ../../../../infrastructure/personal-workstation/README.md
[storage]: ../../../../infrastructure/backup/open-tofu/
[secrets]: ../../../../secrets/
[isp-template]: ../../../../secrets/infrastructure/network/.templates/isp.yaml
[manager]: ../../../../tools/secret-manager/
[manager-guide]: ../../../../tools/secret-manager/README.md
[tools]: ../../../../.config/mise.toml
[profile]: ../../../../.config/arcanum.toml
[bin]: ../../../../bin/
[utilities]: ../../../../tools/
[tests]: ../../../../tests/
[launcher]: ../../../../tests/run-tests.sh
[runner]: ../../../../tools/test-runner/
[components]: ../../../../tests/components/
[self]: ../../../../tests/components/tools/test-runner/
[scenarios]: ../../../../tests/scenarios/
[decision]:
  ../../../work/items/development/test-runner/WI-0008-organise-component-tests-and-scenarios/README.md#why-separate-the-suites
[native]:
  ../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
[guide]: ../../guides/development/test-runner.md
[trace]: ../../../../tools/agents/trace/README.md
[home]: ../../../../infrastructure/network/sites/home/
[vlans]: ../../../../infrastructure/network/sites/home/vlans/
[router]:
  ../../../../infrastructure/network/sites/home/open-tofu/router-os/
[layout]: ../../conventions/README.md
[sops]: ../../../../.sops.yaml
[ignore]: ../../../../.gitignore
