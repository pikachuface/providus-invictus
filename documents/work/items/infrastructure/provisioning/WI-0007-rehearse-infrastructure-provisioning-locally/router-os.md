# RouterOS rehearsal

Check the first OpenTofu plan over port 3 on a disposable
MikroTik Cloud Hosted Router (CHR).

The [lab][progress] stops after the plan and certificate check.
[Later steps](#proposed-pull-requests) need owner approval.
A virtual console cannot prove RB5009 recovery.

<details open>
<summary><strong>Contents</strong></summary>

- [First boot only](#first-boot-only)
- [Identify the interfaces](#identify-the-interfaces)
- [Connect three virtual cables](#connect-three-virtual-cables)
- [Prepare the same configuration](#prepare-the-same-configuration)
- [Hand over to OpenTofu](#hand-over-to-opentofu)
  - [Why these choices?](#why-these-choices)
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
interface names. Only port 3 is in use for the plan. Packet
checks on all three ports remain proposals.

| Port | Endpoint | Purpose |
| --- | --- | --- |
| 2 | Access point stand-in | Send and observe tagged traffic. |
| 3 | Operator | Reach the RouterOS API from Trusted 90. |
| 4 | Server stand-in | Check management and VM traffic. |

QEMU receives [open TAP handles] so the clients need neither
VMs nor a shared host network. Leave port 1 (WAN) and unused
CHR ports disconnected.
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
Namespaces share the workstation kernel. Use trusted code only.
Keep secrets, private data and live networks out.

## Prepare the same configuration

The supervisor copies only [declared][manifest] home site files.
From tracked VLANs the [sandbox] accepts only the ID, subnet,
gateway, dynamic DHCP switch and range. Put `devices` last.
The filter omits that list and whole comment lines. An unexpected
setting stops the launch.

OpenTofu reads the [router code][root] in a temporary workspace
with the same [relative paths][loader] and resource keys.
The [lab adapter][tofu] supplies synthetic WAN settings and
overrides [RB5009 defaults][hardware] with [CHR names][identity]
and a fresh bridge MAC. Keep [native checks][offline] on their
original inputs.

## Hand over to OpenTofu

The [first plan][check] shows whether OpenTofu proposes
changes to the access path.

1. The [worker] logs in and [identifies interfaces][inventory]
   on fresh CHR. It fills in [console.rsc][script] for this run,
   sets temporary credentials, enables API-SSL, opens the path
   through Trusted 90 to Management 99 and waits for port 3 to
   forward.
2. OpenTofu starts offline with fresh state, a restricted
   environment, a read-only lockfile and a [local mirror][tools].
   The [provider] trusts the certificate read from the console.
   It reaches `10.10.99.1:8729` through `10.10.90.1` on port 3
   without DHCP or DNS.
3. [imports.tf][imports] declares [imports][Import] for the
   bridge, port 3 membership, two VLAN interfaces and their
   gateways. The [check][matches] requires unchanged imports
   and additions. OpenTofu doesn’t manage the accounts,
   certificate or API service.
4. Trusting another certificate for the same address must yield
   just one error, an unknown issuer on the router connection.

### Why these choices?

The coordinator chose this design after the [trial][progress].

- **Stalled plans.** The [adapter][tofu] stops a plan after
  five seconds and restarts it until the deadline. The longest
  successful plan under load took one second. Failed plans
  aren’t retried. Plans only read. **Never retry apply blindly.**
  A [lost reply][retry] can leave a new object on CHR missing
  from OpenTofu state.
- **Certificate.** CHR signs its own certificate for `10.10.99.1`.
  The private key stays on CHR. No workstation CA is needed.
  Each guest has its own certificate, so trusting a different
  one for the same address tests identity without a second guest.
- **Certificate retry.** CHR can [briefly refuse][retry] its
  new certificate. The console tries the API-SSL assignment
  up to five times, one second apart.
- **Clock.** The trial needed no adjustment, so the console
  leaves the clock alone.
- **Console values.** The plan detects differences on import,
  so we don’t generate console commands from OpenTofu.
- **Bridge VLANs.** RouterOS adds entries for VLAN interfaces.
  The console leaves the bridge VLAN table to OpenTofu because
  importing static entries requires internal numbers.
- **WAN.** The console removes the initial DHCP client after
  checking it. OpenTofu plans a [disabled client][wan].

## Acceptance checks

Later packet checks would run after apply and again after
a clean second plan. Set expectations from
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

The [supervisor][cleanup] enforces the deadline and handles
launcher loss. The diskless checks cover interruption during
setup and after guest startup. On cancellation the [adapter][tofu]
stops the active OpenTofu process group. The guest must still
stop cleanly. Check the [failure report][failure] for the last
confirmed goal, reason and disposal status.

Stop only this run’s processes. Close their handles and remove
its links, namespaces, guest disks, plans, credentials and
state. Never run `tofu destroy` against the router. Stop and
report uncertain ownership or leftovers. An [earlier run][lock]
needed manual cleanup when QEMU inherited a lock.

## Where the code lives

Keep [native checks][offline] and [first-run files][first-run]
with the router. No separate `tools/provisioning/` is needed.

The [lab] owns isolation, guest lifetime and cleanup. Its
[offline tests][lab-tests] run separately from the [diskless
scenarios][cases], [first boot][boot], [console cases][console]
and [first plan][scenario]. The [test runner][runner] requires
[explicit opt-in][guide] to discover scenarios. Keep CI to
offline checks with synthetic data. Packet checks would belong
in `tests/scenarios/infrastructure/network/sites/home/`.

## Proposed pull requests

Step 1 is [implemented][progress]. The owner decides separately
on each later step.

1. **Open the path on port 3.** Plan against disposable CHR
   and reject a wrong certificate.
2. **Switch OpenTofu to REST over HTTPS.** This avoids the
   [affected library][retry]. Replace `api-ssl` with `www-ssl`,
   grant `rest-api`, change [`hosturl`][provider], remove plan
   restarts and repeat the check. [WI-0004][access] leaves the
   transport open and already proposes HTTPS for WebFig.
3. **Apply the plan.** Apply exactly the checked plan on the
   same guest. Plan again with the same state and inputs.
   Require no changes. Compare static objects from the console
   with the expected inventory. An empty plan covers only
   managed objects.
4. **Finish an interrupted apply.** Stop OpenTofu during writes.
   Resume on the same guest and repeat the checks in step 3.
   Unrelated resources must survive. Report cleanup failures,
   require complete disposal and verify a fresh start.
   [WI-0004][recovery] covers physical recovery.

[Packet checks](#acceptance-checks) would follow later. Record
tagged Management traffic on port 4 separately.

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
[access]:
  ../../network/WI-0004-rebuild-the-home-network/access.md#protect-the-router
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
[progress]: README.md#open-the-path-on-port-3
[retry]: README.md#found-while-testing
[worker]: ../../../../../../tools/lab/adapters/worker.py
[sandbox]: ../../../../../../tools/lab/adapters/sandbox.py
[tofu]: ../../../../../../tools/lab/adapters/open_tofu.py
[matches]: ../../../../../../tools/lab/models/first_plan.py
[check]: ../../../../../../tools/lab/README.md#check-the-first-plan
[tools]: ../../../../../../tools/lab/README.md#prepare-opentofu
[failure]: ../../../../../../tools/lab/README.md#read-a-failure-report
[first-run]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#first-run-on-chr
[script]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/first-run/console.rsc
[imports]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/first-run/imports.tf
[scenario]:
  ../../../../../../tests/scenarios/infrastructure/network/router-os-open-tofu/test_plan.py
[manifest]:
  ../../../../../../tests/scenarios/infrastructure/network/router-os-open-tofu/manifest.json
