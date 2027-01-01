---
status: in-progress
---

# Browse and edit secrets in the terminal (WI-0009)

See which secrets a component needs, fill them in and pass them
to a command without ever saving them unencrypted.

<details open>
<summary><strong>Contents</strong></summary>

- [What the owner asked for](#what-the-owner-asked-for)
- [Screens](#screens)
- [Templates](#templates)
- [Commands](#commands)
- [Design](#design)
- [Keep values private](#keep-values-private)
- [Outcomes to verify](#outcomes-to-verify)
- [Left out](#left-out)
- [Alternatives](#alternatives)

</details>

## What the owner asked for

All on 1 January 2027, word for word.

> I think I would like to develop a tool to like manage the secrets.
> Something like a in terminal TUI tool in which you could like browse
> the the secrets. Edit the templates for the secrets files (eg how the
> secret files look like, withotu any secrets in them like the keys only)
> part of this tooling would be also the way we would pass the secrets
> into the things that requrie them

> Yeah I think the python with textual and csutom like templates are the
> way to go I think

> I want the templates to sit next to the enrcypted files but sinide
> .templates I think like in its folder so it doesnt get too much.
> Also I would like a field for descritpion. Would like NAME, Description
> and then Details which would be opned and you could see exactly what it
> does (normaly hidden not sure how it would fit otherwise)

The owner then approved the screens below, the template format and
installing Textual with uv: “Yeah sounds good, lets get to it.”

The [UniFi setup](../../../infrastructure/network/WI-0004-rebuild-the-home-network/README.md)
waits for this tool. Creating its `wifi.enc.yaml` is the first real use.

## Screens

Values stay hidden. **Enter** opens the details of an entry.

```text
 Secrets
 ─────────────────┬────────────────────────────────────────────────────────
 ▸ network/wifi ✗ │   Name                      Description        Value
   network/isp  ✓ │   UNIFI_USERNAME            UniFi account      ••••••
   backup/restic✓ │   UNIFI_PASSWORD            UniFi account      ••••••
                  │ ▾ TF_VAR_personal_password  fg-net password    missing
                  │     Everyone at home joins fg-net with it.
                  │     OpenTofu sets it in UniFi. After a change,
                  │     every device has to join again.
                  │     Random password: 20 characters
                  │   TF_VAR_guests_password    Guest password     empty
 ─────────────────┴────────────────────────────────────────────────────────
 Enter details   e edit   g random   s show   t template   / search   q quit
```

**t** opens the template entry. The screen reminds you that
templates aren’t encrypted.

```text
 Template entry · network/wifi
 ──────────────────────────────────────────────────────────────────────────
 Name            TF_VAR_personal_password
 Description     fg-net password
 Random length   20
 Details         Everyone at home joins fg-net with it.
                 OpenTofu sets it in UniFi. After a change,
                 every device has to join again.
 ──────────────────────────────────────────────────────────────────────────
 Ctrl+S save    Ctrl+N new entry    Ctrl+D delete    Esc back
```

## Templates

Each folder with encrypted files has its own `.templates/`.

```text
secrets/infrastructure/network/
├── .templates/
│   ├── isp.yaml
│   └── wifi.yaml
├── isp.enc.yaml
└── wifi.enc.yaml
```

```yaml
description: Wi-Fi passwords and the UniFi account
secrets:
  TF_VAR_personal_password:
    description: fg-net password
    details: |
      Everyone at home joins fg-net with it.
      OpenTofu sets it in UniFi. After a change,
      every device has to join again.
    random_length: 20
```

- `description` is required. `details` and `random_length` are optional.
- Every entry is required by the component that uses the file.
- A name must work as an environment variable. One dot selects
  a value inside a group, as in `wan_ip_configuration.gateway`.
- Reject unknown fields and duplicate names. A `value:` field typed
  by hand then fails before anyone commits it.
- Saving from the screen keeps comments, order and the formatting
  of entries it didn’t change.

## Commands

| Command | Result |
| --- | --- |
| `./bin/secrets` | Open the screens |
| `./bin/secrets run network/wifi -- COMMAND` | Start the command with these secrets as environment variables |

`run` names every missing or empty entry and exits without starting
the command. It passes the entries listed in the template. If the
encrypted file holds others, it names them in a warning. A file
with groups can’t be passed on, and `run` says so.

The command replaces the tool’s process in the folder you called it
from. It keeps its terminal, signals and exit status.

File names are relative to `secrets/infrastructure/`.

## Design

Follow [Python repository tools](../../../../../knowledge/conventions/python-tools.md).

| Path under `tools/secret-manager/` | Responsibility |
| --- | --- |
| `models/` | Template rules, entry states, random passwords |
| `adapters/` | Find files, read and write templates, call SOPS |
| `execution/` | Set, rename, delete and run |
| `views/screens/` | Textual screens |

The command is `bin/secrets`, the folder is `secret-manager`.
`.gitignore` skips every folder called `secrets` outside
`secrets/infrastructure/`, and that guard should stay. Python’s own
`secrets` module would clash with the name too. Git needs one new
exception, for `secrets/infrastructure/**/.templates/*.yaml`.

**One source per fact.** The template says which entries exist and
what they mean. The encrypted file holds the values. The tool keeps
no state of its own.

**States without decrypting.** SOPS leaves names and empty values
readable. The screens read `missing`, `empty` or *has a value*
straight from the encrypted file, so browsing needs no age key.
An entry that only the encrypted file has is shown as `no template`.
**t** then opens the form with its name filled in.

**Change one value at a time.** `sops set --value-stdin` changes
a value in place and works on the current file. The first value of
a new file goes through `sops encrypt --filename-override`, which
applies `.sops.yaml`. Write the result to a temporary file beside
the target and rename it.

**Rename without losing a value.** Write the value under the new
name, remove the old name, then change the template. An interruption
can leave both names, never neither. Refuse a name that’s taken.

**Delete.** Ask first and name the entry. Remove the value, then
the template entry.

**Random passwords** use letters and digits from Python’s `secrets`.
Ask before replacing an existing value.

**Template changed elsewhere.** Before saving, compare the file with
the version you opened. If it changed, keep it and say so.

**Installing Textual.** `tools/secret-manager/` holds `pyproject.toml` and
`uv.lock`. The launcher runs `uv sync --locked` into `.cache/` and
starts that Python directly. With `uv run`, the command started by
`run` would inherit the tool’s own Python on its `PATH`.
Textual draws the screens. `ruamel.yaml` keeps comments in templates.

## Keep values private

- Pass values to SOPS through standard input, never as arguments.
- Decrypt only for **s**, a rename and `run`. Keep the result in memory.
- Hide a shown value when the selection moves, another screen opens
  or the entry changes.
- Turn off Textual’s command palette. It offers a screenshot that
  would save a shown value to disk.
- **A crash must not print a value.** Textual 8.2.8 prints local
  variables with its tracebacks. In a trial the value of a password
  field appeared three times.
- No command prints a value. Errors name the file and entry only.

## Outcomes to verify

Use made-up values, a throwaway age key and the real SOPS in
a temporary checkout. Never decrypt the files in `secrets/`.

| Start | Action | Expected |
| --- | --- | --- |
| Template without an encrypted file | Open | Every entry is `missing` |
| Same | Set one value | New file, encrypted by the `.sops.yaml` rule, others still `missing` |
| No age key | Open | All states shown. Showing a value reports the missing key |
| Value with quotes, `$`, `%`, `ü` | `run` | The command receives exactly these characters |
| One entry missing, one empty | `run` | Both named, the command never starts |
| Command that exits with 7 | `run` | Exit status 7 |
| Command that asks a question | `run` in a terminal | It sees a terminal and the answer |
| Value shown | Move, edit, open the template, crash | No longer on screen, not in the crash output |
| Existing value | Random, decline | Value unchanged |
| Entry with a value | Rename | Same value under the new name, old name gone |
| Same | Stop after the first step | Value still there |
| Template with comments | Edit another entry | Comments and order unchanged |
| Template edited in an editor meanwhile | Save | Refused, the other edit survives |
| Typo in a field name | Open | File, entry and field named. Other files still work |
| Any of the above | Search the checkout and temporary folders | No value in clear text |

Run all of it with `./bin/run-tests`. A missing tool fails the run.

## Left out

- **Values with several lines**, such as private keys. None exist yet.
  The screen says so and refuses to edit one.
- **Creating commits.** The owner commits the changed files.
- **Passing groups on.** Only the ISP file has one and nothing reads
  it automatically yet.
- Moving `bin/backup` to `run`. It works and has its own checks.

## Alternatives

| Option | Why not |
| --- | --- |
| [SecretSpec](https://secretspec.dev) 0.22.0 | Worked with our files. `run` hides every value in the output with no way to turn it off, so programs lose their terminal. `check` creates missing passwords without asking and empty values count as found. |
| [sops-tui](https://github.com/brpaz/sops-tui) | Opens whole files in an editor, knows no templates and can decrypt a file in place. |
| `sops exec-env` inside `run` | Takes the command as one shell string and passes entries the template doesn’t know. |
