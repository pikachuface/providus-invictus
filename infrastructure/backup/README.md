# Back up and restore local state

Use Backblaze to recover state you can’t rebuild from Git.

The storage has been [set up](#set-it-up-once) since
31 December 2026.

<details open>
<summary><strong>Contents</strong></summary>

- [What gets saved](#what-gets-saved)
- [Set it up once](#set-it-up-once)
- [Replace the key](#replace-the-key)
- [When `rotate` stops](#when-rotate-stops)
- [Save and check](#save-and-check)
- [Go back to an older version](#go-back-to-an-older-version)
- [Recover on a new workstation](#recover-on-a-new-workstation)
- [`check` stopped](#check-stopped)

</details>

## What gets saved

[`./bin/backup`](../../bin/backup) saves folders directly under
`.local/state/`, skipping loose files and hidden folders. Names
use `a-z`, `0-9` and `-`, with no leading hyphen.

Deleting a worktree or running `git clean -dfx` removes its local
state. **All worktrees share the versions of each folder name.**
Latest means the last upload from any of them.

## Set it up once

The **master key** controls your whole Backblaze account. Keep it
only in Vaultwarden. Enter it only at the `rotate` prompt, never
in a file, variable, chat, issue or commit, or on a command line.
For retries, `rotate` uses the Linux kernel keyring to keep the
ID and key in memory for 15 minutes. Other programs you run can
read both during that time.

1. Start a new branch from an up-to-date `main`. On Linux, install
   `keyctl` (package `keyutils`). Have your age key ready.
   [Set up mise] and run
   `mise install opentofu restic sops` at the repository root.
   If your shell doesn’t load mise, put `mise exec --` before each
   command, as in `mise exec -- ./bin/backup rotate`.
2. Get the Backblaze master key and its ID from Vaultwarden.
   If you lost the key, [generate a new one][master]. **This
   invalidates only the old master key.** In the Backblaze console
   under *B2 Cloud Storage*, open *Application Keys*. Choose
   *Generate New Master Application Key* and confirm. Save the ID
   and key in Vaultwarden. Backblaze shows the key only once.
3. Run `./bin/backup rotate`. Enter the ID and key when prompted.
   The terminal hides the key. Type `yes` only if OpenTofu plans
   `2 to add, 0 to change, 0 to destroy` (the bucket and restic key),
   or `1 to add` if an earlier try already made the bucket.
   Otherwise type `no`. Look for `The new key works.` and a
   reminder to commit and push the encrypted file.
4. [Save any other folders](#save-and-check), then run
   `./bin/backup check`. It ends with `Read all saved data [OK]`.
5. Commit `secrets/infrastructure/backup/restic.enc.yaml`, push
   and merge. **Until you push, this disk holds the only copy of
   the backup password.**

## Replace the key

Replace the **restic key** anytime, **immediately** if you suspect
a leak. On a new branch from an up-to-date `main`, run
`./bin/backup rotate`. Approve only these plans with `yes`.
Otherwise type `no`.

1. Create the key — `1 to add, 0 to change, 0 to destroy`.
2. Revoke the old key — `0 to add, 0 to change, 1 to destroy`.

`rotate` tests the new key with a temporary file, allowing up
to a minute for a reply. It replaces the encrypted file only
after that test passes. The upload and `restic check` must pass
before the second plan. Commit, push and merge promptly. Other
checkouts use the revoked key until they pull the change.

## When `rotate` stops

Look for `[FAILED]` or `Stopped at:`. Commit and push the encrypted
file if it changed. Retry in the same checkout and never run two
`rotate` commands at once.

- **Wrong repository password**, **different restic keys** or
  **missing state** — Get the latest encrypted file first. If
  `rotate` still reports missing state or a key mismatch, restore
  the state. Skip the first command if the folder is missing.

  ```sh
  mv .local/state/open-tofu ~/open-tofu-before-restore
  ./bin/backup download open-tofu
  ```

- **Test backup key** — Nothing was removed. Check the connection,
  wait a few minutes and run `./bin/backup rotate` again. If it
  fails the same way twice, stop and keep the output.
- **Check repository** — `repository is already locked` most likely
  means that another command is running. Wait for it, then retry.
- **You answered `no`** — Run `./bin/backup rotate` again when ready.
- **Save final state** — Any old key is already gone. Retry only
  `./bin/backup upload open-tofu`.

If first setup stopped after saving the encrypted file but before
**Save final state**, the next `./bin/backup rotate` replaces
that key once. Expect [both plans](#replace-the-key), `1 to add`
then `1 to destroy`.

## Save and check

Keep GitHub access and your age key available outside Vaultwarden,
which runs on the server. Without the key you can’t read the backup.

1. Stop services that write to the folders you’ll save. Changes
   during upload can mix old and new files in one version.
2. From the worktree root, run `./bin/backup upload` for all
   folders or name one or more, as in `./bin/backup upload unifi`.
   Look for `Saved .local/state/unifi to backup storage.`
3. Run `./bin/backup check`. It lists every version (snapshot),
   then downloads all saved data to verify it. Check **Time**
   because restic doesn’t compare your local files.

A linked folder stops the command. An unreadable file stops just
that folder’s upload. If the latest version is incomplete, upload
again or restore an earlier version by ID.

## Go back to an older version

To restore yesterday’s UniFi settings, stop the controller first.

1. Run `./bin/backup check`. Under the `unifi` tag, find yesterday’s
   **Time** and copy the **ID**.
2. Move the folder out of `.local/state/`. Downloads won’t
   overwrite it. Run `mv .local/state/unifi ~/unifi-before-restore`.
3. Run `./bin/backup download unifi ID` with the ID you copied.

## Recover on a new workstation

Start with Linux, Git and internet access.

1. Clone the private GitHub repository and enter its root.
2. Restore your age key to `~/.config/sops/age/keys.txt`.
3. [Set up mise] in your shell and run `mise install restic sops`.
4. Run `./bin/backup check`. The tags give you the folder names.
5. Run `./bin/backup download FOLDER` for each folder’s latest copy.

## `check` stopped

Fix the first failure and run `./bin/backup check` again.

- **Arguments** — Check names, links and extra arguments.
- **Required programs** — Install the missing tool.
- **Decrypt secrets** — Check `secrets/infrastructure/backup/restic.enc.yaml`
  and your age key.
- **Contact storage** — Check the restic repository address and
  bucket access. If no answer comes within 25 seconds, retry online.
- **Password** — [Look up `RESTIC_PASSWORD`](../../tools/secret-manager/README.md#look-up-a-secret)
  in `backup/restic` with `./bin/secrets`, which opens this file read-only.
- **Backups for all folders** — Upload any folder missing a backup.
- **Repository locked** — Wait for the other command to finish.
- **Read all saved data** — Keep your local files. Read
  [restic’s troubleshooting guide][repair] before any repair.
  `restic find --pack ID` shows which versions a damaged pack affects.

To list snapshots by hand, [set up the secret manager](../../tools/secret-manager/README.md#fill-in-a-missing-secret).
Start in a shell without `RESTIC_…` or `AWS_…` variables of your
own. They can hide snapshots or receive the storage key.

```sh
./bin/secrets run backup/restic -- restic snapshots
```

[Set up mise]: https://mise.jdx.dev/getting-started.html
[master]: https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys
[repair]: https://restic.readthedocs.io/en/stable/077_troubleshooting.html
