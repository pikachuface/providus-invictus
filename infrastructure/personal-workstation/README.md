# Workstation services

Run services on Linux from the root of your original checkout. Git doesn’t store the data.
Extra worktrees start without it but [share the same backups][folders].

<details open>
<summary><strong>Contents</strong></summary>

- [Change access point settings](#change-access-point-settings)
- [If something fails](#if-something-fails)
  - [Recover controller data](#recover-controller-data)
- [Add or update a service](#add-or-update-a-service)

</details>

## Change access point settings

**On the new network the access point can’t reach UniFi yet.**
It needs a [DNS name and firewall rule][network] first.

You need Docker with Compose and a [working backup setup](../backup/README.md#set-it-up-once).
If you rely on mise for `restic` or `sops` and your shell doesn’t load mise, put
`mise exec --` before each command.

1. Run `./bin/service unifi` and leave the terminal open. The address appears
   after about half a minute. The first run can take longer while Docker downloads the images.
2. When you see <https://127.0.0.1:8443>, open it in your browser.
   Expect a warning about the self-signed certificate.
3. Make your changes. Wait for the access point to apply them, then press **Ctrl+C**.
   Wait for `Saved .local/state/unifi to backup storage.`

Once UniFi is ready, ending the session stops and removes the containers before backup.
Closing the terminal does the same. A second Ctrl+C won’t interrupt shutdown.
After a reboot UniFi stays off. The access point should keep working.

Only this workstation can open the page. Any device that can reach the workstation
can use TCP 8080 and UDP 3478.

## If something fails

- **Startup failed or interrupted.** The command skips the backup. Read any container
  messages and check that Docker is running and the ports are free.
- **Crash, reboot, power cut or failed shutdown.** Your latest changes may be missing
  from the backup. Rerun `./bin/service unifi` to take over any running containers.
  Wait for the address, then press Ctrl+C.
- **Unexpected stop.** If all containers exit or Docker loses track of them, the command
  reports an error even when the backup succeeds. Look for `Saved`.
- **Backup failed.** Your changes stay in `.local/state/unifi/`. Fix the reported problem,
  reconnect if offline and run `./bin/backup upload unifi` while UniFi is stopped.

### Recover controller data

UniFi won’t start without `.local/state/unifi/`. Run `./bin/backup download unifi` to restore it.
**Don’t bypass this check with `mkdir -p .local/state/unifi`.** An empty controller
can’t manage your access point and its data becomes the latest backup. If that happened,
[restore an older version][restore]. Starting from scratch requires resetting the access point.

## Add or update a service

**To add a service**, choose a [valid folder name][folders] and create
`services/<name>/compose.yaml` here. Follow the [UniFi example][compose].

- Put `x-ready-message: Open …` on one unquoted line at the top level, replacing `…` with the address.
- Add a health check. Without one, running containers count as ready.
- Mount each Compose service’s data from `${SERVICE_DATA}/<compose service>`.
  The command refuses a symlink here because the backup would save only the link.
  Use `SERVICE_USER` and `SERVICE_GROUP` for your numeric user and group IDs so you
  can read and back up the files.

**To update UniFi or MongoDB**, read the release notes first.

1. Run `./bin/service unifi`, wait for the address, press Ctrl+C and confirm the backup
   succeeded. Note the time so you can find that version again.
2. Copy the version tag and digest from the image’s **Tags** tab on Docker Hub into
   [`compose.yaml`][compose].
3. Run `./bin/service unifi` again and check that the access point comes online.

If the update fails, stop UniFi. Restore **both** the old `compose.yaml` from Git and
[the data saved in step 1][restore] before trying again.

[compose]: services/unifi/compose.yaml
[folders]: ../backup/README.md#what-gets-saved
[restore]: ../backup/README.md#go-back-to-an-older-version
[network]: ../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/recovery.md#recover-the-access-point
