# Browse and edit secrets in the terminal

Use [`./bin/secrets`](../../bin/secrets) to find, edit or pass secrets to a command.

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

Run `./bin/secrets` at the repository root. Press **Left** for files or **Right** for entries.
Use **Up** and **Down** to select a row.

| Mark or state | What to do |
| --- | --- |
| ✓ | All required values look encrypted. Nothing to fill in. |
| ✗ | Check for missing values or add a template entry with **t**. |
| ! | Select the file to see the error. |
| `missing` | The file lacks this entry. Press **e** to add its value. |
| `empty` | The entry exists. Press **e** to fill it in. |
| `••••••` | The value is hidden. Press **s** to see it. |
| `not encrypted` | [Repair the readable entry](#if-something-goes-wrong) before committing. |
| `no template` | Press **t** to describe this unlisted entry. |

After **e**, type one line and press **Enter**. Or press **g** to generate and save a password.
Commit and push the files shown after each save. In the diff, every entry looks changed.
That’s expected, because SOPS encrypts the whole file again. Press **q** to quit.

## Change a value

Select the entry and press **e**. The field starts blank. Type the full replacement
and press **Enter**. Pressing **Enter** on a blank field or **Esc** changes nothing.
**g** replaces the value with a generated password after you confirm with **y**.

Commit and push the files shown. Changing the file alone won’t update the service.

## Look up a secret

Press **/**, enter part of a file name, entry name or description and press **Enter**.
The tool jumps to the first match. There, **Enter** opens the details and **s** shows the value.
Press **s** again or move away to hide it.

## Pass secrets to a command

In `./bin/secrets run FILE -- COMMAND`, use the file name from the left column.
Put the command and its arguments after `--`.

The command inherits your environment plus the template entries. `run` warns about extra
entries and skips them. A missing or empty value stops the command from starting, even
if your shell already has that variable. So does a template without entries.

Every program the command starts can read these secrets too, so put only the program that
needs them after `--`.

### For example

To list your backup snapshots, start in a shell without `RESTIC_…` or `AWS_…` variables
of your own.

```sh
./bin/secrets run backup/restic -- restic snapshots
```

## Describe an entry or add a file

**Templates are public.** Put only names and explanations here. Use **e** for secret values.

- **Existing entry** — Select it and press **t**.
- **Another entry** — Press **t**, then **Ctrl+N** for a blank form.
- **New file** — Press **n**, enter a name such as `network/wifi` and press **Enter**.
  This creates the template. Press **t** to add the first entry. The first value you save
  creates the encrypted file.

Use **Tab** to move between fields. Fill in **Name** (such as `API_TOKEN`) and **Description**.
**Details** can explain where to find the value. **Random length** sets how many letters
and digits **g** generates (20 by default). **Ctrl+S** saves. **Esc** discards your edits.

Renaming an entry moves its value. **Ctrl+D** asks before deleting **both the entry and its value**.
Commit and push the files shown.

## What stays private

You can browse names and see what’s missing without decrypting anything. The tool keeps
decrypted values only in memory and never writes them to a file. A terminal recording can capture a value you reveal, and the
command you run can print or save any value it receives.

## If something goes wrong

- **`not encrypted`** — Anyone with the file can read that secret. Don’t commit the file.
  **If you pushed it, replace the secret at its source.**
  - **You typed the line in by hand** — Remove it from the `.enc.yaml` file and reopen
    `./bin/secrets`. [Add the entry](#describe-an-entry-or-add-a-file) with **t** if needed,
    then save the value with **e**.
  - **Anything else** — Restore an earlier version of the file. Removing a line that SOPS
    wrote makes the whole file unreadable.
- **SOPS could not decrypt it** — Check your age key in `~/.config/sops/age/keys.txt` or
  the file named by `SOPS_AGE_KEY_FILE`. Check for hand edits or a merge conflict too.
- **File changed on disk** — The tool loaded it again. Nothing was saved. Check and retry.
  If your file or entry is gone, nothing is selected until you choose again.
- **Power failure during a save** — Press **s** on each value you saved before you commit.
- **Comment or non-text value** — With a comment or a number in the encrypted file,
  you can show text values but can’t change them here. Use
  `sops edit secrets/infrastructure/network/wifi.enc.yaml` with the path of your file.
- **`backup/restic` is read-only** — Use [`./bin/backup rotate`](../../infrastructure/backup/README.md#replace-the-key)
  to replace the storage key. Changing the repository password by hand could lock you out of
  old backups.
- **`run` says the file contains groups** — `run` can’t pass grouped values such as
  `wan_ip_configuration.gateway` in `network/isp`. You can still edit them here.
