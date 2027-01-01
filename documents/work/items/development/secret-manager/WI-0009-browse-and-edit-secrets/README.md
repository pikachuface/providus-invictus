---
status: in-progress
---

# Browse and edit secrets in the terminal (WI-0009)

See which secrets a component needs, fill them in and pass them
to a command without ever saving them unencrypted.

**Still open** — The owner’s first use of the [terminal tool][guide]
with the real age key will be to create `wifi.enc.yaml` for the
[UniFi setup](../../../infrastructure/network/WI-0004-rebuild-the-home-network/README.md).

<details open>
<summary><strong>Contents</strong></summary>

- [What the owner asked for](#what-the-owner-asked-for)
- [What was checked](#what-was-checked)
- [Templates](#templates)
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

The owner approved the browser, the template form and file format,
deleting a value together with its entry and installing Textual
with uv. “Yeah sounds good, lets get to it.”

## What was checked

On 1 January 2027 the coordinator checked revision `8a22497f` on Linux.
The [secret manager tests][tests] used made-up values, real SOPS
and throwaway age keys in temporary checkouts.

| Command | Result |
| --- | --- |
| `./bin/run-tests` | 392 component tests passed, including 78 for the secret manager |
| `./bin/run-tests --self-test` | 379 runner tests passed |
| `./bin/run-tests --verify` | 26 manifests verified |

Neither test run had failures, errors or skips. While building the
tool, the developer planted 13 mistakes in disposable copies, and
the tests caught all of them.
The coordinator also used the tool in a real terminal with
made-up secrets at 80 and 120 columns.

## Templates

The [template form][form] edits one entry at a time.
The [ISP template][isp] shows a group and the [restic template][restic]
shows individual entries.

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
- The first save may normalise indentation. Comments stay, except
  those beside an entry you delete.

The [read-only rule for `backup/restic`][problems] applies even
without a template. Only `./bin/backup rotate` checks the replacement
against the backup tool’s own state.

## Design

The [browser][guide] keeps the short description in the list
and expands the details on demand so the other entries stay visible.

[Passing secrets to a command][run] uses the template as the list
of required variables. The command replaces the tool’s process
in the folder you called it from, without a shell in between.
It keeps its terminal, signals and exit status.

File names are relative to `secrets/infrastructure/` and can’t lead
outside it. Symbolic links are refused.

The code follows [Python repository tools](../../../../../knowledge/conventions/python-tools.md).

| Path under `tools/secret-manager/` | Responsibility |
| --- | --- |
| `models/` | Template rules, entry states, random passwords |
| `adapters/` | Find files, read and write templates, call SOPS |
| `execution/` | The save routine and `run` |
| `views/screens/` | Textual screens |

The launcher is `bin/secrets`, but the code can’t live in
`tools/secrets/`. The ignore rules protect folders called
`secrets`, and Python already has a `secrets` module. We chose
`tools/secret-manager/` to keep that protection and avoid the
name clash. Git makes an exception for public templates under
`secrets/infrastructure/**/.templates/*.yaml`.

**One source per fact.** The template says which entries exist and
what they mean. The encrypted file holds the values. The tool keeps
no state of its own.

**Browsing needs no age key.** SOPS leaves names and empty values
readable, enough to show the [entry states][states].

**An answer belongs to its question.** A key press takes the file and
entry once and passes both to the question, the save and the reload.
Looking up the selection again could change another secret, because
Textual may still be switching files when the next key arrives.

**Random passwords** use Python’s `secrets` module. The [template][form]
can override the default length.

**Installing Textual.** `tools/secret-manager/` holds `pyproject.toml` and
`uv.lock`. The launcher runs `uv sync --locked` into `.cache/` and
starts that Python directly. With `uv run`, the command started by
`run` would inherit the tool’s own Python on its `PATH`. [mise][mise] supplies `uv`.
Textual draws the screens. `ruamel.yaml` keeps comments in templates.

## Save without losing anything

**Every save that changes a value encrypts the whole file again.**
Git shows every entry as changed. In return, the current
`.sops.yaml` decides who can read every entry. A template-only
edit leaves the encrypted file alone.

Setting, renaming and deleting use [one save routine][save].

1. Reject a name that’s taken or a clash between a group and a
   value. Prepare any template change in memory.
2. Lock the checkout so two copies of the tool can’t save together.
   If either file changed since opening, reload both and stop.
3. Before changing values, refuse the whole edit if the file has a
   comment or a non-text value. Converting the file through JSON can
   drop comments or change types. SOPS tags the types, but not a
   comment someone typed in later, so any `#` counts as a comment.
4. Decrypt in memory, apply the change and send the complete result
   to `sops encrypt` through standard input.
5. Before writing anything, stop if the entry names differ or a
   nonempty value still equals its plaintext. In a trial, a
   readable value shaped like `ENC[…]` passed the display check.
6. Write the encrypted copy beside the original, decrypt it and
   compare it with the expected result. If the template changed,
   write its copy and read it back too.
7. Check both originals again. If unchanged, replace the encrypted
   file first, then the template. Each replacement is atomic.

**If preparation fails**, both originals survive. A new file never
replaces one that appeared meanwhile.

**If only the first replacement works**, say which one and load both
files again. After a rename the value is safe under its new name and
shown as `no template`. After a deletion the entry is `missing`.

An editor or `sops edit` doesn’t know the lock. Its change is lost if
it saves between step 7’s check and the replacement.

## Keep values private

- Pass values to SOPS through standard input, never as arguments.
- Remove inherited `SOPS_*` settings except the ones that locate the
  age key. `SOPS_AGE_RECIPIENTS` would override who can read the file.
- Decrypt only to show, edit, save or pass on a value. Keep it in memory.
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
- Keep values out of the tool’s messages, including errors.

See [what stays private][privacy] for the limits.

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
| Template without entries | `run` | The command never starts |
| Command that exits with 7, or asks a question | `run` in a terminal | Same exit status, sees a terminal and the answer |
| Value shown | Move, edit, open the template, crash | Hidden, and not in the output after a crash |
| `TEXTUAL_LOG` set | Enter a value | No log |
| Existing value | Edit, press Enter with the field blank | Value unchanged |
| Existing value | Random, decline | Value unchanged |
| Entry with a value | Rename, delete and confirm | Only this entry changes. Others decrypt to the same values |
| Same | Delete and decline, or rename to a name that’s taken | Nothing changes |
| A group | Save a value under the group’s name, or the other way round | Refused |
| File with an empty entry | Set another entry | Saved, the empty one stays `empty` |
| Any change | SOPS fails or is killed halfway, or the disk is full | Both originals unchanged, no copy left behind |
| Rename, delete | The template can’t be replaced | Reports it and shows the state on disk |
| Two copies of the tool | Save at the same time | Both entries saved, or one refused |
| File changed in an editor meanwhile | Show, edit or save | Reloaded with a message. The other change survives |
| Selected file or entry removed meanwhile | Edit again | Nothing is selected, no other value changes |
| Two files with an entry of the same name | Switch files and edit at once | Only the value named in the question changes |
| `SOPS_AGE_RECIPIENTS` set to another key | Save | Encrypted for the key in `.sops.yaml` |
| Name or group ending in `_unencrypted` | Save | Refused, nothing written |
| Value with several lines, existing or pasted | Edit | Refused as a whole |
| `backup/restic`, with and without a template | Edit, random, rename, delete | Refused, names `./bin/backup rotate` |
| Template with comments | Edit another entry | Comments and order unchanged |
| Encrypted file with a comment or a number | Set a value | Refused, nothing written |
| Typo in a field name | Open | File, entry and field named. Other files still work |
| Any of the above | Search the checkout, home and temporary folders | No value in clear text |

Run the suite with `./bin/run-tests`. The runner’s Python handles
the model tests. Checks that need the tool’s own Python start it
separately and compare the reported observation with the expected
result. A missing tool, a skipped check or no result fails the run.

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
| `sops set --value-stdin` (first design, `e206fea`) | A failed write truncated the file. Four concurrent saves reported success, but only one or two new entries survived. Even on a copy, `sops set` kept the old recipients and left a value readable under the file’s old rules. |
| [SecretSpec](https://secretspec.dev) 0.22.0 | Worked with our files. `run` hides every value in the output with no way to turn it off, so programs lose their terminal. `check` creates missing passwords without asking and empty values count as found. |
| [sops-tui](https://github.com/brpaz/sops-tui) | Opens whole files in an editor, knows no templates and can decrypt a file in place. |
| `sops exec-env` inside `run` | Takes the command as one shell string and passes entries the template doesn’t know. |

[guide]: ../../../../../../tools/secret-manager/README.md
[states]: ../../../../../../tools/secret-manager/README.md#fill-in-a-missing-secret
[save]: ../../../../../../tools/secret-manager/execution/save.py
[form]: ../../../../../../tools/secret-manager/README.md#describe-an-entry-or-add-a-file
[run]: ../../../../../../tools/secret-manager/README.md#pass-secrets-to-a-command
[privacy]: ../../../../../../tools/secret-manager/README.md#what-stays-private
[problems]: ../../../../../../tools/secret-manager/README.md#if-something-goes-wrong
[isp]: ../../../../../../secrets/infrastructure/network/.templates/isp.yaml
[restic]: ../../../../../../secrets/infrastructure/backup/.templates/restic.yaml
[tests]: ../../../../../../tests/components/tools/secret-manager/
[mise]: ../../../../../../.config/mise.toml
