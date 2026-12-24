# Proposed RouterOS rehearsal

Follow one disposable run from a fresh MikroTik Cloud Hosted
Router (CHR) to a second OpenTofu plan with no changes.

**[WI-0007](README.md) proposal only.** The checks below have
not run. The first technical question is whether OpenTofu can
take over the objects needed for login without cutting off the
operator.

<details open>
<summary><strong>Contents</strong></summary>

- [Connect three virtual cables](#connect-three-virtual-cables)
- [Prepare the same configuration](#prepare-the-same-configuration)
- [Hand over to OpenTofu](#hand-over-to-opentofu)
- [Acceptance checks](#acceptance-checks)
  - [Tagged VLAN 99 entering port 4](#tagged-vlan-99-entering-port-4)
  - [Failure and cleanup](#failure-and-cleanup)
- [Where the code would live](#where-the-code-would-live)
- [Proposed pull requests](#proposed-pull-requests)

</details>

## Connect three virtual cables

One QEMU/KVM guest is enough. On Linux, give each endpoint its
own [network namespace][namespaces] and one temporary virtual
Ethernet link (TAP) directly to the corresponding CHR adapter.

| Port | Endpoint | Purpose |
| --- | --- | --- |
| 2 | Access point stand-in | Send and observe tagged traffic. |
| 3 | Operator | Provision the router and prove fresh access. |
| 4 | Server stand-in | Check management and VM traffic. |

Leave port 1 (WAN) and unused ports disconnected. Run QEMU
in a fourth, disconnected namespace. Pass it [open TAP handles]
so the clients need neither VMs nor a shared host network.
An [earlier lab][shim] let guests reach the host through the
same link the host used to reach them.

**Before boot**, compare actual attachments and open handles
with this run’s allowlist. Reject physical links, host IP paths,
NAT, default libvirt networking and any other IPv4 or IPv6 exit.
Check file access separately. Allow only essential files and
devices, the private bootstrap console and restricted result
pipes. Exclude inherited credentials and unrelated sockets.

Limit privileges to setup. Run provisioning unprivileged.
Verify isolation independently of RouterOS. In a synthetic
test, add an unexpected link to a dummy network and check
that setup refuses to boot. Verify the topology still confines
traffic when CHR permits forwarding. Never probe live systems.
Namespaces share the workstation kernel, so this proposal
covers trusted code and synthetic data only.

## Prepare the same configuration

Use the [home OpenTofu root][root] and keep its resource keys.
Make the RB5009 [factory port names][ports], including SFP+,
and [fixed bridge MAC][bridge] hardware inputs. Preserve the
physical defaults. Give CHR unique MAC addresses for this run.

Build a disposable copy with the [same relative paths][loader].
From the seven reviewed manifests, copy only network fields,
including required DHCP ranges. Set each `devices` map to
`{}`. Supply synthetic WAN settings and fresh identifiers.
Exclude home inventory, secrets, credentials and state.

Run the [native checks][offline] separately on their original
inputs because the topology tests check actual reservations.
In the lab, initialise OpenTofu 1.13.11 offline with a read-only
lockfile, a local mirror of RouterOS provider 1.99.1 and fresh
state before any import.

## Hand over to OpenTofu

The console has one job. Establish enough access for the
operator to take over through port 3.

1. **Identify the guest before writing.** Match assigned MACs
   to factory names observed in CHR. Stop on a missing or
   ambiguous match. Adapter count and order need proof. An
   extra disconnected adapter might represent the spare SFP+.
2. **Prepare access.** Derive the minimum Trusted 90 and
   Management 99 gateway setup from the declarations used by
   OpenTofu. Avoid maintaining a second policy script. Set the
   clock, temporary local credentials and an API-SSL certificate
   with `10.10.99.1` as an IP subject alternative name. Give
   the operator the public CA certificate independently of
   the connection it will verify.
3. **Prove access from port 3.** Use a static address and route
   through `10.10.90.1` only, without DHCP or DNS. Authenticate
   to `10.10.99.1:8729` over the [encrypted API][provider].
   Check that a wrong CA or target fails. Close the console
   and prove a fresh login works.
4. **Adopt existing objects.** Match each static object needed
   by the root to exactly one resource address and [import] it
   into this run’s state. Stop on ambiguous matches. Check the
   [first-boot DHCP client][chr] on `ether1` against the WAN
   mapping before adopting it as the [disabled client][wan].
   Exclude dynamic bridge VLAN entries. Prove each import with
   the pinned provider before relying on it.
5. **Review the plan.** Stop on an unexpected change or any
   replacement of the access path. Apply only the reviewed saved
   plan with the real provider. Open a new login and check the
   traffic below. Repeat with the same state and inputs. Expect
   an empty plan, another fresh login and the same observations.

## Acceptance checks

Use [WI-0004][policy] to set expectations independently of the
code under test. Record the revision. From each endpoint, send
tagged and untagged requests to the relevant VLAN gateways.
Match replies and forwarded frames to their requests and check
which tags appear on each link.

| Port | Expected traffic | Reject |
| --- | --- | --- |
| 2 | Tagged 10, 20, 30, 50 and 99 only | Untagged, 40 and 90 |
| 3 | Untagged Trusted 90 | Client-selected VLANs |
| 4 | Untagged Management 99, tagged 30 and 40 | 10, 20, 50, 90 |

Port 2 describes the target in [PR #44][ap] at [`338781b`][new].
The [`10737b6` baseline][old] admits untagged Personal on port 2.
Use that as a historical control. On port 3 distinguish priority
tags (VID 0) from a client selecting a VLAN.

Check both directions between ports 2 and 4. VLAN 30 stays
tagged on both. VLAN 99 carries a tag on port 2 and none on
port 4. Verify VLAN 40 traffic on port 4 stays off port 2.

For each rejection, capture the transmission and watch the
expected receiving link for a matching frame. Prove a known
good exchange works before and after each attempt. A timeout
alone, a failed control or a missing capture is **inconclusive**.

### Tagged VLAN 99 entering port 4

**Record the result first.** The [bridge] uses `admit-all` and
PVID 99 on port 4. [Untagged output][membership] does not tell
us whether the port accepts a Management frame already tagged
on arrival.

Send a uniquely identifiable broadcast tagged 99 into port 4.
Capture its transmission and record whether it appears tagged
99 on port 2. Before and after this test, send an untagged
broadcast from port 4 and confirm it arrives tagged 99 on
port 2. Missing evidence makes the observation inconclusive.
Neither outcome decides policy or replaces the ordinary port 4
checks.

### Failure and cleanup

On failure, stop provisioning and report the last completed
step. A supervisor independent of the launcher tracks resources
from creation and enforces a time limit even if the launcher dies.

Stop only this run’s processes. Close their handles and remove
its links, namespaces, disk overlays, plans, credentials and
state. Never run `tofu destroy` against the router. Stop and
report uncertain ownership or leftovers. An [earlier run][lock]
needed manual cleanup when QEMU inherited a lock.

Check success, interruption and launcher death. Verify nothing
owned by the run remains, unrelated resources survive and a
fresh run can start.

## Where the code would live

Keep native checks with the router. These proposed boundaries
let deployment reuse provisioning without importing the lab.

- `tools/provisioning/` would prepare, plan and apply changes.
- `tools/lab/` would own isolation, guest lifetime and cleanup.
- `tests/lab/` would test the lab code itself.
- `tests/scenarios/network/` would own packet expectations.

[WI-0002][runner] covers the test runner. Today `./bin/run-tests`
[finds][discovery] and [imports][suites] Python `test_*.py` files.
Exclude lab scenarios before ordinary discovery imports them,
even for an explicit directory. Importing code must never start
a lab. An explicit opt-in could reuse existing steps and reports.
Keep CI to general offline checks with synthetic data.

## Proposed pull requests

Each change would give the reviewer one result to check.

1. Compare offline plans before and after separating hardware
   inputs. Keep RB5009 behaviour and resource addresses intact.
2. Demonstrate isolation and cleanup, including launcher death
   and refusal of an unexpected attachment.
3. Prove the console handoff and imports. Show that a wrong
   target or unsafe plan stops the run before apply.
4. Run the full packet checks twice around an unchanged plan.
   Report the port 4 observation separately.

[open TAP handles]:
  https://www.qemu.org/docs/master/system/invocation.html
[namespaces]:
  https://man7.org/linux/man-pages/man7/network_namespaces.7.html
[shim]:
  https://github.com/pikachuface/homelab/blob/7c4c0b859c005d2ccfa8c981944426b2611107d0/backlog/active/WI-0026-vm-proxmox-debug.md#L19-L22
[root]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/main.tf
[ports]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/ports.tf
[bridge]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[loader]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/vlans.tf
[offline]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
[provider]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/providers.tf
[import]: https://opentofu.org/docs/language/import/
[chr]:
  https://manual.mikrotik.com/docs/getting-started/installation-and-upgrade/install/chr-installation/
[wan]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/routing/addresses.tf
[policy]:
  ../../network/WI-0004-rebuild-the-home-network/access.md#connect-the-ports
[ap]: https://github.com/pikachuface/magnum-opus/pull/44
[new]:
  https://github.com/pikachuface/magnum-opus/blob/338781b721f695907cf71cf195c6bc1901f3ebfb/infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[old]:
  https://github.com/pikachuface/magnum-opus/blob/10737b65a2ebb39c2d4516fe2ee55113fe8f1c39/infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[membership]: https://manual.mikrotik.com/docs/bridging-and-switching/
[lock]:
  https://github.com/pikachuface/homelab/blob/7c4c0b859c005d2ccfa8c981944426b2611107d0/backlog/active/WI-0054-install-scenarios.md#L126-L146
[runner]:
  ../../../development/test-runner/WI-0002-run-infrastructure-tests/README.md#scope
[discovery]:
  ../../../../../../tools/test-runner/discovery/selection.py
[suites]: ../../../../../../tools/test-runner/discovery/suites.py
