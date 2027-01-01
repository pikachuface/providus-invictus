# Browse and edit secrets in the terminal

Use [`./bin/secrets`](../../bin/secrets) to see what’s missing, save a value or pass a file’s
secrets to a command.

<details open>
<summary><strong>Contents</strong></summary>

- [Fill in a missing secret](#fill-in-a-missing-secret)
- [Change a value](#change-a-value)
- [Look up a secret](#look-up-a-secret)
- [Pass secrets to a command](#pass-secrets-to-a-command)
- [Describe an entry or add a file](#describe-an-entry-or-add-a-file)
- [What stays private](#what-stays-private)
- [If something goes wrong](#if-something-goes-wrong)

</details>

## Fill in a missing secret

Have your age key ready. You need Python 3.13 or later, `uv` and `sops` on your path.
With [mise](../../.config/mise.toml) active, run `mise install python uv sops` once.
The first start needs internet access to download the Python packages.

1. Run `./bin/secrets` in a terminal at the repository root.
2. Press **Left** to choose a file and **Right** to choose an entry. Use **Up** and **Down**
   in either list. Select a row marked `missing` or `empty`.
3. Press **e**, enter the value on one line and press **Enter** to save. Or press **g** to
   generate and save a password. The row now shows `••••••`.

Press **q** to quit. **Commit and push the changed files yourself.** Look under
[`secrets/infrastructure/`](../../secrets/infrastructure/) for the `*.enc.yaml` file and
any template you changed in `.templates/`. When you save a value, SOPS encrypts the whole
file again, so Git shows every entry as changed.

## Change a value

Select the entry and press **e**. The field starts blank. Type the full replacement
and press **Enter**. Pressing **Enter** on a blank field or **Esc** changes nothing.
With **g**, confirm with **y** to replace an existing password.
Changing the file alone won’t update the service that uses it.

## Look up a secret

Press **/**, type part of a file name, entry name or short description and press **Enter**.
The first match is selected. **Enter** expands the description and details.
Press **s** to show the value. Press **s** again or move away to hide it.

## Pass secrets to a command

In `./bin/secrets run FILE -- COMMAND`, replace `FILE` with the name from the left column.
Put the command and its arguments after `--`.

The command inherits your environment. Each template entry sets a variable for that command.
An extra entry in the encrypted file produces a warning and is skipped. If any required value
is missing or empty, the command won’t start, even if your shell already has that variable.

### For example

To list [backup snapshots](../../infrastructure/backup/README.md#check-stopped), start in a shell
without `RESTIC_…` or `AWS_…` variables of your own.

```sh
./bin/secrets run backup/restic -- restic snapshots
```

## Describe an entry or add a file

**Templates are public.** Put only names and explanations here. Use **e** for secret values.

- **Existing entry** — Select it and press **t**. This also works for `no template`.
- **Another entry** — Press **t**, then **Ctrl+N** for a blank form.
- **New file** — Press **n**, enter a name such as `network/wifi` and press **Enter**.
  This creates the template. Press **t** to add the first entry. The first value you save
  creates the encrypted file.

Fill in **Name** and **Description**. Use an environment variable name such as `API_TOKEN`.
**Details** can explain where to find it. **Random length** sets how many letters and digits
**g** generates (20 by default). Press **Ctrl+S** to save or **Esc** to go back.

Renaming an entry moves its value. **Ctrl+D** asks before deleting **both the entry and its value**.

## What stays private

You can browse names and see what’s missing without decrypting anything. The tool keeps
decrypted values in memory. A terminal recording can capture a value you reveal, and the
command you run can print or save any value it receives.

## If something goes wrong

- **No key** — Restore your age key to `~/.config/sops/age/keys.txt` or set
  `SOPS_AGE_KEY_FILE` to its path. Check that the key matches [`.sops.yaml`](../../.sops.yaml).
- **File changed on disk** — The tool reloaded the file and discarded your unsaved edit.
  Check the latest entries before trying your change again.
- **`backup/restic` is read-only** — Use [`./bin/backup rotate`](../../infrastructure/backup/README.md#replace-the-key)
  to replace the storage key. Changing the repository password by hand could lock you out of
  old backups.
- **`run` reports groups** — A ✓ means every template entry looks encrypted.
  In `network/isp`, `gateway` belongs to the `wan_ip_configuration` group.
  You can edit `wan_ip_configuration.gateway` here. For `run`, choose a file with
  a template and no groups.
