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
- [Save without losing anything](#save-without-losing-anything)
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

The owner then approved the screens below, the template format,
deleting a value together with its entry and installing Textual
with uv: “Yeah sounds good, lets get to it.”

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

**n** adds a new file. It asks for a name such as `network/wifi` and
creates an empty template.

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

- An entry needs a `description`. Its `details` and `random_length`
  are optional, and so is the `description` of the file.
- Every entry is required by the component that uses the file.
- A name must work as an environment variable. One dot selects
  a value inside a group, as in `wan_ip_configuration.gateway`.
- Names and groups ending in `_unencrypted` and the name `sops` are
  refused. SOPS stores the first in clear text and keeps its own data
  in the second.
- Unknown fields and duplicate names are errors. The tool shows
  file, entry and field, and the other files still work.
- Templates are public to everyone who can read the repository. Git
  doesn’t check them.
- The first save may normalise indentation. Comments stay, except
  those beside an entry you delete.

**`backup/restic` is read-only here**, with or without a template.
`./bin/backup rotate` replaces that file and checks it against its
own state. Changing the password by hand would lock the owner out of
every older backup. The tool shows the file and names that command.

## Commands

| Command | Result |
| --- | --- |
| `./bin/secrets` | Open the screens |
| `./bin/secrets run network/wifi -- COMMAND` | Start the command with these secrets as environment variables |

`run` names every missing or empty entry and exits without starting
the command. An inherited variable never fills a gap. It passes the
entries listed in the template. If the encrypted file holds others,
it names them in a warning. A file with groups can’t be passed on,
and `run` says so. The same goes for a file without a template.

The command replaces the tool’s process in the folder you called it
from, without a shell in between. It keeps its terminal, signals and
exit status and otherwise sees your usual environment.

File names are relative to `secrets/infrastructure/` and can’t lead
outside it. Links are refused.

## Design

Follow [Python repository tools](../../../../../knowledge/conventions/python-tools.md).

| Path under `tools/secret-manager/` | Responsibility |
| --- | --- |
| `models/` | Template rules, entry states, random passwords |
| `adapters/` | Find files, read and write templates, call SOPS |
| `execution/` | The save routine and `run` |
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
readable. The screens read each state from the encrypted file, so
browsing needs no age key.

| In the encrypted file | Shown as |
| --- | --- |
| Nothing | `missing` |
| `""` | `empty` |
| `ENC[…]` | `••••••` |
| Anything else | `not encrypted` |

An entry that only the encrypted file has is shown as `no template`.
**t** then opens the form with its name filled in.

**Random passwords** use letters and digits from Python’s `secrets`.
Ask before replacing an existing value.

**Installing Textual.** `tools/secret-manager/` holds `pyproject.toml` and
`uv.lock`. The launcher runs `uv sync --locked` into `.cache/` and
starts that Python directly. With `uv run`, the command started by
`run` would inherit the tool’s own Python on its `PATH`. `uv` joins
the tools in `.config/mise.toml`.
Textual draws the screens. `ruamel.yaml` keeps comments in templates.

## Save without losing anything

Setting, renaming and deleting share **one routine**. In trials SOPS
reported success for a value it stored in clear text, cut a file
short when a write failed and lost entries when two programs saved
at once. So SOPS never touches the real file here.

1. Take a lock, so that two copies of the tool can’t save together.
2. Stop if the encrypted file or the template changed since it was
   opened. Keep the other change and say so.
3. Decrypt the current values in memory. Refuse a new name that is
   taken, a value where a group is and a group where a value is.
   Then work out the complete expected content.
4. Pass that content to `sops encrypt` through standard input, with
   this checkout’s `.sops.yaml`, and read the result into memory.
5. Check that every value is encrypted. Only an empty one may stay
   readable.
6. Write the encrypted result beside the original, decrypt it and
   compare it with the expected content. Prepare the new template
   the same way and read it back.
7. Repeat step 2, then replace the encrypted file and after it the
   template, each in one step.

A change to the template alone leaves the encrypted file as it is.

**If it fails before step 7**, both originals stay and the copies go.
A new file never replaces one that appeared meanwhile.

**If only the first replacement works**, say which one and load both
files again. After a rename the value is safe under its new name and
shown as `no template`. After a deletion the entry is `missing`.

Delete asks first. It names the entry and says that its value goes too.

Encrypting everything again means Git shows all entries of a file as
changed. In return there is one way to save, and the file always
follows the current `.sops.yaml`.

An editor or `sops edit` doesn’t know the lock. Its change is lost if
it saves between step 7’s check and the replacement. After a power
failure, check the file before you commit it.

## Keep values private

- Pass values to SOPS through standard input, never as arguments.
- Remove inherited `SOPS_*` settings except the ones that locate the
  age key. `SOPS_AGE_RECIPIENTS` would override who can read the file.
- Decrypt only to show, save or pass on a value. Keep it in memory.
- Hide a shown value when the selection moves, another screen opens
  or the entry changes.
- **A crash must not print a value.** Textual prints local variables
  with its tracebacks, also after the screen has closed. Report only
  the kind of error and where it happened.
- Remove `TEXTUAL_*` settings before importing Textual and turn off
  its command palette. They can log every key or save a screenshot.
- Open the screens only in a terminal. Textual draws on standard
  error, which could be redirected to a file.
- Show names, descriptions and values as plain text, never as markup.
- No command prints a value. Errors name the file and entry only.

The tool can’t protect a value from a recorded terminal or from the
command that receives it.

## Outcomes to verify

Use made-up values, a throwaway age key and the real SOPS in
a temporary checkout. Never decrypt the files in `secrets/`.

| Start | Action | Expected |
| --- | --- | --- |
| Template without an encrypted file | Open | Every entry is `missing` |
| Same | Set one value | New file, readable with the key in `.sops.yaml`, others still `missing` |
| Encrypted file without a template | Describe one entry | New template with this entry |
| No age key | Open | All states shown. Showing a value reports the missing key |
| Value with quotes, `$`, `%`, `ü`, spaces at the end | Set, then `run` | The command receives exactly these characters |
| One entry missing, one empty, both set in the caller’s environment | `run` | Both named, the command never starts |
| Command that exits with 7, or asks a question | `run` in a terminal | Same exit status, sees a terminal and the answer |
| Value shown | Move, edit, open the template, crash | Hidden, and not in the output after a crash |
| `TEXTUAL_LOG` set | Enter a value | No log |
| Existing value | Random, decline | Value unchanged |
| Entry with a value | Rename, delete and confirm | Only this entry changes. Others decrypt to the same values |
| Same | Delete and decline, or rename to a name that’s taken | Nothing changes |
| A group | Save a value under the group’s name, or the other way round | Refused |
| File with an empty entry | Set another entry | Saved, the empty one stays `empty` |
| Any change | SOPS fails or is killed halfway, or the disk is full | Both originals unchanged, no copy left behind |
| Rename, delete | The template can’t be replaced | Reports it and shows the state on disk |
| Two copies of the tool | Save at the same time | Both entries saved, or one refused |
| File changed in an editor meanwhile | Save | Refused, the other change survives |
| `SOPS_AGE_RECIPIENTS` set to another key | Save | Encrypted for the key in `.sops.yaml` |
| Name or group ending in `_unencrypted` | Save | Refused, nothing written |
| Value with several lines, existing or pasted | Edit | Refused as a whole |
| `backup/restic`, with and without a template | Edit, random, rename, delete | Refused, names `./bin/backup rotate` |
| Template with comments | Edit another entry | Comments and order unchanged |
| Typo in a field name | Open | File, entry and field named. Other files still work |
| Any of the above | Search the checkout, home and temporary folders | No value in clear text |

Run all of it with `./bin/run-tests`. Its Python has no Textual, so
the tests start the tool’s own Python. Each of them must report what
it observed. A missing tool, a skipped check or no result fails the run.

## Left out

- **Values with several lines**, such as private keys. None exist yet.
  The screen says so and refuses to edit one.
- **Creating commits.** The owner commits the changed files.
- **Passing groups on.** Only the ISP file has one and nothing reads
  it automatically yet.
- **Filtering the command’s environment** or reserving names like `PATH`.
  Templates are reviewed like code, and the command already runs with
  the owner’s environment today.
- **Blocking copy and paste.** Copying a shown password is the owner’s choice.
- Moving `bin/backup` to `run`. It works and has its own checks.

## Alternatives

| Option | Why not |
| --- | --- |
| [SecretSpec](https://secretspec.dev) 0.22.0 | Worked with our files. `run` hides every value in the output with no way to turn it off, so programs lose their terminal. `check` creates missing passwords without asking and empty values count as found. |
| [sops-tui](https://github.com/brpaz/sops-tui) | Opens whole files in an editor, knows no templates and can decrypt a file in place. |
| `sops exec-env` inside `run` | Takes the command as one shell string and passes entries the template doesn’t know. |
