# RouterOS rehearsal

Use a disposable MikroTik Cloud Hosted Router (CHR) to verify
that each hardware role matches one factory Ethernet interface.

**Approval ends at read-only identification and disposal.** See
[WI-0007][progress] for progress. Console configuration, the
OpenTofu handoff and packet checks below are proposals. A virtual
console cannot prove recovery from factory settings on an RB5009.

<details open>
<summary><strong>Contents</strong></summary>

- [First boot only](#first-boot-only)
- [Identify the interfaces](#identify-the-interfaces)
- [Connect three virtual cables](#connect-three-virtual-cables)
- [Prepare the same configuration](#prepare-the-same-configuration)
- [Hand over to OpenTofu](#hand-over-to-opentofu)
- [Acceptance checks](#acceptance-checks)
  - [Tagged VLAN 99 entering port 4](#tagged-vlan-99-entering-port-4)
  - [Failure and cleanup](#failure-and-cleanup)
- [Where the code lives](#where-the-code-lives)
- [Proposed pull requests](#proposed-pull-requests)

</details>

## First boot only

Boot a [verified CHR image][image] in the existing isolated lab.
Give each boot a new writable copy, even when both cases share
one run directory. The second boot must start from the original
image even if the first guest wrote to its disk.

The worker reads serial output only. Require a live QEMU process
and the exact version and fresh login prompt below, including
both carriage returns and the trailing space.

```python
b"MikroTik 7.24.8 (long-term)\r\r\nCHR Login: "
```

A temporary isolated trial produced those bytes on three starts
at about 3.3 seconds each. Keep the existing 10-second deadline.
See the [work item](README.md#routeros-first-boot) for the
separate implementation check.

At `ready`, kill the launcher relay in one case and request a
stop through the relay in the other. Require [confirmed
disposal][cleanup] in both. The lab sends no RouterOS shutdown
command. If control closes during startup, stop and reap QEMU
without counting disposal as proof of readiness.

Send no input and save no console transcript. First boot
uses no credentials, makes no configuration changes and runs
neither OpenTofu nor traffic checks.

## Identify the interfaces

Run the [console cases][console]. In the results, look for *Prove
login with a fresh console command* and *Match nine roles and the
WAN DHCP client*. These check [first login][chr] and interface
identity independently of the prompt-only tests.

Give each of the [nine hardware roles][hardware] one `e1000`
adapter with a unique, locally administered MAC address generated
for this run. Attach the three verified TAPs to ports 2, 3 and 4.
Give WAN, ports 5–8 and the spare SFP+ stand-in **no network
backend**. The stand-in represents a role only.

1. On a fresh guest, require a read-only command to succeed
   before reporting `authenticated`. Kill the launcher relay
   here and require [confirmed disposal][cleanup].
2. Log in to another fresh guest. [Match each assigned MAC][map]
   to exactly one Ethernet interface. Require its original and
   current MACs to match the assignment and its current name to
   match its factory name. Expect `ether1` through `ether9`,
   each exactly once. Reject extra Ethernet interfaces.
3. Require the sole [initial DHCP client][chr] to use the name
   found for `port_1_wan`. Only then report `identified`,
   request a stop through the relay and confirm disposal.

The [inventory command][inventory] reads only `/interface/ethernet`.
It excludes bridges, VLANs and other non-Ethernet interfaces.
The worker checks the names internally. The report doesn’t list
them. Neither TAP order nor an `ether1` label alone proves which
adapter represents WAN. The check needs no lease, packet exchange
or configuration writes.

## Connect three virtual cables

The [lab] gives each endpoint its own Linux
[network namespace][namespaces] and temporary virtual Ethernet
link (TAP). First boot uses just the three existing TAPs in
port order 2, 3, 4. This says nothing about RouterOS factory
interface names. The endpoint roles below are proposed.

| Port | Endpoint | Purpose |
| --- | --- | --- |
| 2 | Access point stand-in | Send and observe tagged traffic. |
| 3 | Operator | Provision the router and prove fresh access. |
| 4 | Server stand-in | Check management and VM traffic. |

QEMU runs in a fourth, disconnected namespace. It receives
[open TAP handles] so the clients need neither VMs nor a shared
host network. Leave port 1 (WAN) and unused CHR ports disconnected.
An [earlier lab][shim] let guests reach the host through the
same link the host used to reach them.

**Before boot**, compare actual attachments and open handles
with this run’s allowlist. Reject physical links, host IP paths,
NAT, default libvirt networking and any other IPv4 or IPv6 exit.
Check file access separately. Allow only essential files and
devices and restricted result pipes. Keep the serial console
private to the worker in the console cases.
Exclude inherited credentials and unrelated sockets.

Limit privileges to setup. Run provisioning unprivileged.
The [wiring checks][cases] cover an extra TAP and swapped
handles before boot. Whether traffic stays confined when CHR
permits forwarding remains untested. Never probe live systems.
Namespaces share the workstation kernel. Use only trusted code
and synthetic data.

## Prepare the same configuration

The rest of the rehearsal needs owner approval.

Use the [home OpenTofu root][root] and keep its resource keys.
The [RB5009 hardware defaults][hardware] supply the factory port
names, including SFP+, and the fixed bridge MAC. Give CHR unique
MAC addresses for this run.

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

**Before console writes**, verify the expected fresh CHR state
and [identify the interfaces](#identify-the-interfaces) on that
guest. Never reuse a previous run’s mapping.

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
  DHCP client][chr] against the observed WAN mapping before
  adopting it as the [disabled client][wan].
- Retain lab accounts, certificates and API access until disposal.
- Observe dynamic entries separately. Never import them.

Compare all observed static objects with the expected inventory
before and after provisioning. Reject an unexpected address even
if OpenTofu reports no changes.

**Review the saved plan.** Stop on unexpected changes or any
replacement of the access path. Recheck the guest certificate
and adapters against the recorded identity. Stop on a mismatch.
Apply only the reviewed plan. Verify a fresh login on port 3.
Plan again with the same state and inputs. Expect no changes.
This shows only that managed resources have converged.

Test two failures separately. Require the real provider to
reject an unrelated CA. In another run, substitute a different
guest at the same endpoint after planning. Verify the run stops
and the substitute receives zero configuration writes.

## Acceptance checks

The later PR would check traffic after apply and repeat the
checks after a clean second plan. Set expectations from
[WI-0004][policy] independently of the code under test.
Record the revision. From each endpoint, send tagged and
untagged requests to the relevant VLAN gateways.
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

The [lab supervisor][cleanup] enforces a deadline and handles
launcher loss. The diskless checks cover interruption during
setup and after guest startup. For CHR, stop provisioning on
failure and report the last completed step.

Stop only this run’s processes. Close their handles and remove
its links, namespaces, guest disks, plans, credentials and
state. Never run `tofu destroy` against the router. Stop and
report uncertain ownership or leftovers. An [earlier run][lock]
needed manual cleanup when QEMU inherited a lock.

Interrupt provider apply separately from the CHR launcher loss
checks. Check that unrelated resources survive, owned
resources disappear and cleanup failures are reported. Start
fresh. [WI-0004][recovery] covers resuming interrupted recovery.

## Where the code lives

The [lab] owns isolation, guest lifetime and cleanup. Its
[offline tests][lab-tests] run separately from the [diskless
scenarios][cases], [CHR first boot][boot] and
[console cases][console].
The [test runner][runner] requires [explicit opt-in][guide] to
discover scenarios. Keep CI to general offline checks with
synthetic data.

Keep native checks with the router. The proposed
`tools/provisioning/` would let deployment prepare, plan and
apply changes independently of the lab. Packet checks would
belong in `tests/scenarios/infrastructure/network/sites/home/`.

## Proposed pull requests

Both proposals follow [interface identification][identity]
and need owner approval.

1. **Next decision.** Prove the CHR console handoff, target
   checks and imports. Interrupt the provider during apply
   and verify cleanup.
2. **Later packet checks.** Repeat the observations after the
   second plan shows no changes. Report port 4 separately.

[open TAP handles]:
  https://www.qemu.org/docs/master/system/invocation.html
[namespaces]:
  https://man7.org/linux/man-pages/man7/network_namespaces.7.html
[shim]:
  https://github.com/pikachuface/homelab/blob/7c4c0b859c005d2ccfa8c981944426b2611107d0/backlog/active/WI-0026-vm-proxmox-debug.md#L19-L22
[root]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/main.tf
[hardware]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/variables.tf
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
[guide]:
  ../../../../../knowledge/guides/development/test-runner.md#choose-what-to-run
[lab]: ../../../../../../tools/lab/README.md
[image]: ../../../../../../tools/lab/README.md#prepare-the-chr-image
[cleanup]: ../../../../../../tools/lab/README.md#trace-cleanup
[lab-tests]: ../../../../../../tests/components/tools/lab/
[cases]: ../../../../../../tests/scenarios/tools/lab/test_isolation.py
[boot]: ../../../../../../tools/lab/README.md#read-the-evidence
[console]: ../../../../../../tools/lab/README.md#check-the-chr-console
[map]: ../../../../../../tools/lab/models/chr_interfaces.py
[inventory]: ../../../../../../tools/lab/adapters/chr_console.py
[identity]: #identify-the-interfaces
[progress]: README.md#console-login-and-interface-identification
