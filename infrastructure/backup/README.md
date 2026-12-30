# Back up and restore local state

Use Backblaze to recover state you can’t rebuild from Git.

**All three commands stop at Decrypt secrets.** The next change
creates the bucket, key, encrypted SOPS file and restic repository.

<details open>
<summary><strong>Contents</strong></summary>

- [What gets saved](#what-gets-saved)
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
- **Decrypt secrets** — Check the SOPS file below and your age key.
- **Contact storage** — Check the restic repository address and
  bucket access. If no answer comes within 25 seconds, retry online.
- **Password** — Check the restic password in the SOPS file.
- **Backups for all folders** — Upload any folder missing a backup.
- **Repository locked** — Wait for the other command to finish.
- **Read all saved data** — Keep your local files. Read
  [restic’s troubleshooting guide][repair] before any repair.
  `restic find --pack ID` shows which versions a damaged pack affects.

Use SOPS to run restic by hand, for example to list snapshots.
Start in a shell without `RESTIC_…` or `AWS_…` variables of your
own. They can hide snapshots or receive the storage key.

```sh
sops exec-env secrets/infrastructure/backup/restic.enc.yaml \
    'restic snapshots'
```

[Set up mise]: https://mise.jdx.dev/getting-started.html
[repair]: https://restic.readthedocs.io/en/stable/077_troubleshooting.html
