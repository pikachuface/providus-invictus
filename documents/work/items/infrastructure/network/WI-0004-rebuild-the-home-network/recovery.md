# Bootstrap and recovery

Recover the [home network](README.md) with one command from
a prepared Linux workstation. This is a design and verification
handoff. The command does not exist yet.

<details open>
<summary><strong>Contents</strong></summary>

- [Start with a reset router](#start-with-a-reset-router)
- [Keep recovery inputs available](#keep-recovery-inputs-available)
  - [State backups](#state-backups)
- [Recover the access point](#recover-the-access-point)
- [Protect administrative access](#protect-administrative-access)
- [Install stable updates](#install-stable-updates)
- [Prove the rebuild](#prove-the-rebuild)
- [Test maintenance](#test-maintenance)

</details>

## Start with a reset router

A reboot retains the configuration, including mistakes. A
[factory reset][reset] removes the configured recovery path too.
The owner performs any deliberate reset. The bootstrap command
must never reset a device automatically.

1. Keep the WAN disconnected. Connect the Linux workstation to
   **port 3** using the RB5009 [factory access method][factory].
   Confirm the target and its state before writing. Trusted
   addressing is not in place yet.
2. Stage Trusted 90 on port 3 and Management 99 on port 4, their
   gateways and the rules needed for administration. Prepare the
   [manual workstation settings](access.md#use-the-workstation-port)
   so this step can work without DHCP.
3. Open a fresh local administrator session to `10.10.99.1` from
   port 3 before retiring factory access. If that fails, stop and
   verify rollback. Keep port 7 disabled in the managed configuration.
4. Finish switching, routing, firewall and local services. Recheck
   administration and WAN protection before connecting the WAN.
5. Verify the [access policy](access.md) and [local services](services.md).
   A repeat run should recognise completed work, resume an
   interruption and report unexpected state without guessing
   which device or configuration to replace.

The exact handoff from factory access to managed access remains
open. Include firewall ordering, authentication and address
changes in the design for that handoff.

## Keep recovery inputs available

Recovery must work without the cluster, WAN, Tailscale, cloud
services, an active UniFi controller or access to either vault.

| Input | Responsibility |
| --- | --- |
| Local checkout | Known working configuration and bootstrap logic |
| SOPS with age | Encrypted credentials, identity material and other inputs needed before the vaults are available |
| Linux workstation | Local tools, provider packages and access to the separately protected age identity |
| Bitwarden | Personal and administrator credentials for day-to-day use |
| OpenBao | Infrastructure secrets once `vm-identity` is available |

The owner has arranged independent age key recovery. Do not
record private credentials in the work item. Check that offline
recovery can obtain the correct RouterOS and User Manager packages
and [OpenTofu providers][mirror]. Keep a safe path to local
credentials even if the vault client is logged out.

The owner chose reproducible recovery over a routine router
snapshot workflow. Prove the result without a router backup.
[RouterOS backups][backup] omit the User Manager database. Identify
which RADIUS accounts, reservations, keys and certificates must
survive or be reissued. Test that existing devices can authenticate
again. Decide what changes when replacing hardware.

[OpenTofu state][state] binds configuration to device objects.
Keep it protected outside Git. Specify how to check and reconcile
the bindings after a reset, interrupted run or rollback. Avoid
blindly trusting or discarding prior state.

**Future tooling.** Start with the router. Keep secret access,
dependency checks, progress and reporting separable from RouterOS
operations. Consider a shared launcher under [repository tooling][tools]
when server provisioning needs it. Server installation scope and
the interface of the command remain undecided.

### State backups

On 30 December 2026 the owner approved [local state backups][guide].
Keep state on the workstation. OpenTofu builds the server and
must repair the router offline. If the state and its backup are
both lost, the router and servers keep running. Import their
resources into a new state.

The owner chose restic and Backblaze. State contains passwords,
so restic encrypts it locally. We use Backblaze’s S3 interface
[as restic recommends][s3]. A copy of older UniFi data took
36 MB initially and about 0.1 MB per small change in a trial.
With [10 GB free][pricing], we’ll keep every version for now.

On 30 and 31 December 2026 the owner approved `./bin/backup rotate`.
OpenTofu uses Backblaze’s official provider for the private
bucket `providus-invictus-workstation` and its restic key.
Backblaze assigns one region per account, so [`main.tf`][storage]
sets the address directly to keep a login token with the
[master key’s privileges][setup] out of state.

The **restic key** has `listBuckets`, `listFiles`, `readFiles` and
`writeFiles` for this bucket only. Backblaze says `writeFiles`
[allows hiding files by name][keys], and restic released its locks
this way on the first run. Without `deleteFiles`, a leaked key
can’t permanently erase earlier versions.

SOPS encrypts the repository address, key and random password.
`rotate` keeps the password to read old backups and revokes
the old key only after the new one passes its test.
The `open-tofu` backup includes the bucket and key state at
`.local/state/open-tofu/backup/terraform.tfstate`.

On 31 December 2026 the coordinator tested setup, rotation,
interruptions at several steps and a stale checkout with the real
provider, SOPS and restic against a local imitation of Backblaze.
The owner then ran the setup on Backblaze. `./bin/backup check`
passed, and `open-tofu` restored into another folder matched
the original.
**Replacing a key on Backblaze itself is still untested.**

On 31 December 2026 the owner chose [one session][workstation]
instead of separate `start` and `stop` commands. Closing the
session triggers the backup.

Future commands will upload the state folders they change even
if they fail halfway through. The coordinator made one exception
for services that never became ready. Skipping the upload keeps
incomplete data from becoming the latest backup.

**Proposal.** Give Velero a separate bucket and key for Kubernetes
applications so the cluster can’t access workstation backups.

## Recover the access point

On 30 December 2026 the owner chose **UniFi Network 10.6** in
Docker directly on the [Linux workstation][workstation]. The old
controller managed this UAP-AC-Lite. Reusing its data avoids
a reset.

We ruled out [UniFi OS Server][unifi], Ubiquiti’s replacement
for the standalone controller. On Linux it needs Podman, 2 GB
of RAM and 10 GB of free disk space. We couldn’t confirm that
its version of UniFi Network supports this AP.

[Cloud UniFi][support] reports that UniFi Network 10.6 is the
last standalone release. How long it will receive security fixes
is unclear. Run it only while making changes to limit exposure.

**Blocked on the new network.** The AP can’t report to
`http://unifi:8080/inform` until we add the [DNS name][name]
and allow TCP 8080 and UDP 3478 from the AP on Management to
the workstation on Trusted. No test involved the real AP.

An adopted AP should retain its [existing configuration][unifi]
while the workstation is off or running Windows. Allow the AP to
contact local RADIUS independently.

**Proposed first adoption or factory recovery.** Keep the AP on
port 2. Temporarily accept untagged traffic on an isolated setup
network while retaining tagged Management 99. Supply DHCP and
[option 43][adoption] for the controller. Allow only the required
[controller traffic][unifi-ports] to `10.10.90.10`, initially
TCP 8080 and UDP 3478, and verify both host and router firewalls.

Adopt the AP, set the management VLAN and verify it returns on
`10.10.99.2`. Check each SSID and tagged VLAN. Remove temporary
access and restore tagged-only operation. Retain the narrow AP
exception for controller traffic. Verify ordinary clients cannot
use it to reach Trusted.

No manual YAML edits should be necessary. Starting the controller
alone must never enable untagged access. Activation and cleanup
after interruption remain open. Verify the real AP configuration first.

## Protect administrative access

Use [RouterOS Safe Mode][safe] around small, risky changes. A
separate controlling SSH session can protect changes made in other
sessions, including automation. Verify access with a **new login**
before releasing Safe Mode. A surviving established session can
hide a rule that blocks every new login.

Safe Mode has a 100-change history limit. A broken connection can
take about 15 minutes to trigger rollback. Keep batches within
the limit. Reconcile OpenTofu state after a rollback. A package
upgrade or factory reset requires separate recovery planning.

**Port 3 is the only planned administration path.** If DHCP fails,
use the [manual recovery address](access.md#use-the-workstation-port).
MAC WinBox also depends on working Layer 2 access. If a change cuts
port 3 off from Trusted, neither method provides an independent
way back in. Verify rollback before trying that change on hardware.

## Install stable updates

Check for [RouterOS updates][upgrade] on the router itself every
day at **06:00 Europe/Prague**. Follow Stable automatically,
including new stable branches. Install available updates and
reboot without per-release approval. Exclude Testing and
Development. Verify User Manager compatibility and report failures
through monitoring.

A reboot briefly interrupts routing, DNS and authentication.
The workstation and monitoring stack may both be offline. Test
the router's local schedule independently and check service
recovery once monitoring returns.

## Prove the rebuild

Use the Linux workstation’s **one Ethernet port and one cable**.
Keep the cable on **port 3** throughout a factory rebuild. Verify a
fresh login after the address changes. If the connection drops,
check the router’s state before continuing.

Start with offline checks. Use an isolated RouterOS CHR VM on KVM
to rehearse recovery and test policy. Record physical port behaviour
and dual-boot access as unverified until tested on the RB5009. The
only RB5009 serves the live network. Any live test needs separate
approval.

1. Start at factory defaults with the WAN, servers and vaults
   unavailable. Use the prepared workstation. Run the proposed
   command once and verify local administration, local DNS,
   VLANs, DHCP and the intended firewall behaviour.
2. Repeat from a partial setup. Interrupt the transition to
   the managed address and rerun. Verify that access survives
   and that the tool creates no duplicate rules or accounts.
3. Run again against the completed router. Expect no unintended
   changes or reset. Present a different target and verify that
   the tool stops before changing it.
4. Restore the WAN and servers. Check authenticated DNS, time,
   certificates, monitoring and existing client logins. Test a
   normal AP edit and a separate factory adoption. Verify that
   temporary access closes in both success and failure cases.

## Test maintenance

Run both lockout trials **only in the isolated lab**.

1. Block new logins while the original Safe Mode session stays
   connected. Confirm a fresh login detects the failure. Roll back.
2. In a new Safe Mode session, cut the simulated port 3 off from
   Trusted. Verify that losing the session triggers automatic
   rollback without a second port or console intervention.

After each trial, open a fresh login through port 3 and reconcile
OpenTofu state with the restored configuration.

Test the scheduled check with and without an available stable
release. Verify local time, reboot only when required, new SSH and
WinBox sessions, a fresh OpenTofu plan, RADIUS, DHCP, local and
upstream DNS, firewall order and a failed-update notification.
Repeat the local recovery checks after a cold start without the
servers.

[reset]: https://manual.mikrotik.com/docs/cli-reference/system/reset-configuration/
[factory]: https://manual.mikrotik.com/hardware/quick-guide-rb5009ug-plus-s-plus-in/
[mirror]: https://opentofu.org/docs/cli/commands/providers/mirror/
[backup]: https://manual.mikrotik.com/docs/getting-started/configuration-management/backup/
[state]: https://opentofu.org/docs/language/state/
[guide]: ../../../../../../infrastructure/backup/README.md
[setup]: ../../../../../../infrastructure/backup/README.md#set-it-up-once
[storage]: ../../../../../../infrastructure/backup/open-tofu/main.tf
[keys]: https://www.backblaze.com/docs/cloud-storage-s3-compatible-app-keys
[s3]: https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html#backblaze-b2
[pricing]: https://www.backblaze.com/cloud-storage/pricing
[tools]:
  ../../../../../knowledge/conventions/python-tools.md#follow-a-command
[adoption]: https://help.ui.com/hc/en-us/articles/204909754-Remote-Adoption-Layer-3
[unifi-ports]: https://help.ui.com/hc/en-us/articles/218506997-Required-Ports-Reference
[unifi]: https://help.ui.com/hc/en-us/articles/34210126298775-Self-Hosting-UniFi
[workstation]: ../../../../../../infrastructure/personal-workstation/README.md
[name]: services.md#resolve-private-and-public-names
[support]: https://help.cloudunifi.com/standalone-unifi/network-10-6-last-release/
[safe]: https://manual.mikrotik.com/docs/getting-started/configuration-management/
[upgrade]: https://manual.mikrotik.com/docs/getting-started/installation-and-upgrade/upgrade/
