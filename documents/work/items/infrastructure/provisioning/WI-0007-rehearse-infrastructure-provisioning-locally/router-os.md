# Proposed RouterOS rehearsal

Can OpenTofu take over a fresh MikroTik Cloud Hosted Router
(CHR) without cutting off the operator?

**[WI-0007](README.md) proposal only.** The rehearsal starts
at the virtual console. It cannot prove recovery from factory
settings on an RB5009. No VM or hardware checks have run.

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

Keep the [native checks][offline] on their original inputs.
At `a80553e` the coordinator ran an isolated offline comparison
with OpenTofu 1.13.11, a read-only lockfile and a mocked
RouterOS provider 1.99.1. All 21 original tests passed.
The seven copies passed validation. All 38 mocked root resources
retained the same configured attributes. With empty device maps
the original [named-device check][devices] gave `Invalid index`
at lines 63–64. The runner skipped the bridge and routing checks.

## Hand over to OpenTofu

**Before console writes**, verify the expected fresh CHR state.
Match assigned MACs to observed factory names. Stop on missing
or ambiguous matches. Adapter count and order remain unproven.
A disconnected adapter might represent the spare SFP+.

Derive the minimum Trusted 90 and Management 99 gateway setup
from the same declarations as OpenTofu. Set the clock and
temporary credentials. Create a certificate authority (CA)
per run. Issue only this guest’s certificate, with `10.10.99.1`
as an IP subject alternative name. From the console, configure
the API-SSL service to use that certificate. Record it with the
verified adapter inventory. Give the operator the public CA
certificate independently of the connection under test.

**Use port 3 only.** Give the operator a static address and
route through `10.10.90.1` without DHCP or DNS. Close the console
and prove a fresh login. Run every provider operation in the
verified operator namespace with an allowlisted environment,
the fixed [API endpoint][provider] `10.10.99.1:8729` and
certificate verification against this run’s CA. Initialise
OpenTofu 1.13.11 offline with fresh state, a read-only lockfile
and a local mirror of provider 1.99.1 before any import.

**Record who owns each object** created through the console.

- [Import] each managed static object once. Verify its unique
  binding to the expected resource address. Check the [initial
  DHCP client][chr] on `ether1` against the WAN mapping before
  adopting it as the [disabled client][wan].
- Retain lab accounts, certificates and API access until disposal.
- Observe dynamic entries separately. Never import them.

Compare all observed static objects with the expected inventory
before and after provisioning. Reject an unexpected address even
if OpenTofu reports no changes.

**Review the saved plan.** Stop on unexpected changes or any
replacement of the access path. Recheck the guest certificate
and adapters against the recorded identity. Stop on a mismatch.
Apply only the reviewed plan. Verify fresh login and traffic.
Plan again with the same state and inputs. Expect no changes.
This shows only that managed resources have converged. Repeat
the login and packet checks.

Test two failures separately. Require the real provider to
reject an unrelated CA. In another run, substitute a different
guest at the same endpoint after planning. Verify the run stops
and the substitute receives zero configuration writes.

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

Port 2 follows [PR #44][ap] at [`338781b`][new]. Require tagged
admission only and no effective untagged membership, even on
VLAN 1. In a disposable regression test, set `admit-all` and
PVID 1. The check must fail even if no gateway replies. Keep
[`10737b6`][old] as a separate baseline with untagged Personal.
On port 3, distinguish priority tags (VID 0) from VLAN selection.

Test both directions between ports 2 and 4. Keep VLAN 30 tagged
at both ends. Send Management 99 tagged from port 2 and observe
it untagged on port 4. Send it untagged from port 4 and observe
it tagged on port 2. Verify tagged VLAN 40 reaches its gateway
on port 4 and its broadcasts stay off port 2.

For each prohibited frame, require all applicable evidence.

1. Trace a unique broadcast to the intended CHR input interface.
2. Check that effective admission rules and bridge membership,
   including dynamic entries, together exclude the frame.
3. Wherever another endpoint could receive it, verify no matching
   broadcast arrives. Prove the receiving capture works with a
   successful exchange before and after the attempt.

A silent gateway proves nothing. Missing evidence or a failed
control makes the result **inconclusive**.

### Tagged VLAN 99 entering port 4

**Record the result first.** The [bridge] uses `admit-all` and
PVID 99 on port 4. [Untagged output][membership] does not tell
us whether the port accepts a Management frame already tagged
on arrival.

Confirm a unique broadcast tagged 99 enters CHR on port 4.
Record whether it reaches port 2 tagged 99. Before and after,
confirm an untagged Management exchange from port 4 succeeds
with tag 99 visible on port 2. Missing evidence is inconclusive.
Neither outcome decides policy. Check untagged Management and
tagged VLANs 30 and 40 independently.

### Failure and cleanup

On failure, stop provisioning and report the last completed
step. A supervisor independent of the launcher tracks resources
from creation and enforces a time limit even if the launcher dies.

Stop only this run’s processes. Close their handles and remove
its links, namespaces, disk overlays, plans, credentials and
state. Never run `tofu destroy` against the router. Stop and
report uncertain ownership or leftovers. An [earlier run][lock]
needed manual cleanup when QEMU inherited a lock.

Interrupt resource creation and provider apply separately.
Also test success and launcher death. Check that unrelated
resources survive, owned resources disappear and a forced
cleanup failure is reported explicitly. After cleanup, start
fresh. [WI-0004][recovery] covers resuming interrupted recovery.

## Where the code would live

Keep native checks with the router. These proposed boundaries
let deployment reuse provisioning without importing the lab.

- `tools/provisioning/` would prepare, plan and apply changes.
- `tools/lab/` would own isolation, guest lifetime and cleanup.
- `tests/lab/` would contain only offline tests of the lab code.
- `tests/scenarios/` would hold every VM check, including isolation
  and interruption. Its `network/` directory owns packet checks.

[WI-0002][runner] covers the test runner. Today `./bin/run-tests`
[finds][discovery] and [imports][suites] Python `test_*.py` files.
Exclude the scenario tree from ordinary discovery before import.
Selecting it or a subdirectory directly cannot opt in. Imports
must never start a VM. Require explicit opt-in to run scenarios
with the existing steps and reports. Keep CI to general offline
checks with synthetic data.

## Proposed pull requests

Each change would give the reviewer one result to check.

1. Separate hardware inputs in an independent PR. Compare
   offline plans for unchanged RB5009 settings and resource
   addresses. This change needs no VM.
2. Demonstrate isolation and cleanup, including launcher death
   and refusal of an unexpected attachment.
3. Prove the console handoff, imports and target checks.
   Interrupt apply and verify cleanup.
4. Repeat packet checks after the second plan shows no changes.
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
[devices]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/tests/topology.tftest.hcl
[provider]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/providers.tf
[Import]: https://opentofu.org/docs/language/import/
[chr]:
  https://manual.mikrotik.com/docs/getting-started/installation-and-upgrade/install/chr-installation/
[wan]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/routing/addresses.tf
[policy]:
  ../../network/WI-0004-rebuild-the-home-network/access.md#connect-the-ports
[recovery]:
  ../../network/WI-0004-rebuild-the-home-network/recovery.md#prove-the-rebuild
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
