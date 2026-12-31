---
status: in-progress
---

# Rebuild the home network (WI-0004)

Recover the MikroTik RB5009UG+S+IN from factory defaults with one
command on the Linux workstation. Keep local networking, DNS and
administration available when the internet or the servers are down.

**Firewall rules, NAT, DHCP, DNS and NTP are in the code.
None of it has run on the RB5009.** There’s no recovery command yet.
Keep one Ethernet cable on **port 3** throughout recovery.
Prove a fresh login there before enabling default-deny rules.
There is no separate recovery port.

<details open>
<summary><strong>Contents</strong></summary>

- [Resume the work](#resume-the-work)
- [Repository baseline](#repository-baseline)
- [Firewall rules and NAT](#firewall-rules-and-nat)
- [Owner decisions](#owner-decisions)
- [Open questions](#open-questions)
- [Deferred work](#deferred-work)
- [Acceptance checks](#acceptance-checks)

</details>

## Resume the work

**Next decision.** The owner picks a [blocked connection](access.md)
or a [proposal](services.md). The RB5009 plan needs the 3D printer’s
MAC address. Applying it needs separate owner approval.

[State backups](recovery.md#state-backups) have worked with
Backblaze since 31 December 2026. `./bin/backup rotate` uploads
its state automatically. `./bin/service unifi` uploads controller
data after shutdown only if UniFi started successfully.

**First UniFi run pending.** The owner and coordinator will
start [UniFi][adoption] together with the old controller’s data.

On 2026-12-29 the coordinator compared the [RouterOS root][root]
and [mocked plan][wiring] with the [network design](access.md).
The review found no gaps in essential switching or routing.
[Factory adoption of the access point (AP)][adoption] remains
a proposal.

Rehearse [recovery][lab] on an isolated RouterOS CHR VM on KVM
before moving on to Proxmox, Talos Linux and Kubernetes.

| When you need to… | Read |
| --- | --- |
| Connect a cable, assign a VLAN or allow a connection | [Ports, authentication and firewall rules](access.md) |
| Resolve a name, renew a certificate or monitor the router | [Network services](services.md) |
| Start from factory defaults, recover access or update RouterOS | [Bootstrap and recovery](recovery.md) |

Keep the LAN usable at native speed without Tailscale, cloud
services, Kubernetes, the UniFi controller or a running automation
job. External DNS, public certificate renewal and remote access
have their own dependencies. A failure there must leave a local
way to administer the network.

Keep Proxmox reachable on port 4 with the VMs offline. The
Kubernetes VMs will run **Talos Linux** on VLAN 40. Revisit the
K3s names in the [server manifest][servers] when provisioning
the VMs.

## Repository baseline

[PR #29][validation] merged into `main` at `d03051b`. The tracked
[home configuration][home] was unchanged at `faca097`. The
coordinator ran the [offline checks][offline] in a disposable,
network-isolated copy with OpenTofu 1.13.11, the local RouterOS
provider 1.99.1 and a read-only lockfile. `fmt -check -recursive`
and `validate` passed. `test` reported **21 passed, 0 failed**
across 18 manifest runs and 3 [mocked topology runs][topology].

Child module tests supply their own inputs and can miss a swapped
argument in the root. The coordinator confirmed the expected
bridge ports, all VLAN IDs and gateway bindings in the
[verbose mocked root plan][wiring].

The coordinator reran each of the 16 negative cases separately
without `expect_failures` in disposable test files. Each diagnostic
matched the intended fault.

[PR #43][fixtures] merged at `10737b6`. All 21 tests passed
offline. Only the [manifest fixtures][cases] changed. The owner
chose inline HCL with comments and named steps so each input
stays beside its expected result. The validation rules and
router configuration stayed unchanged.

At `8b9436b`, `fmt -check -recursive`, `validate` and **all 21
tests passed** in the same offline environment. The coordinator
compared the configured attributes of all 38 resources in both
[mocked root plans][wiring] (`10737b6` and `8b9436b`) and verified
every bridge port and all seven VLAN interfaces and gateways.

Only [port 2][ap] changed. At `10737b6` the bridge assigned
untagged traffic to Personal. At `8b9436b` the configuration
admits only VLAN-tagged frames on port 2, omits its Personal
PVID and adds it to the tagged members of VLAN 10.

No CHR or live tests ran at `8b9436b`. The live router and AP
settings, advertised routes and recovery procedure remain unverified.

- [The RouterOS root][root] wires switching, routing, firewall
  rules, NAT, [MAC access][system], DHCP, DNS and NTP.
  The [VLAN loader][loader] reads seven [manifests][vlans].
  Other system settings still need implementation and wiring.
- The [bridge][bridge] assigns port 3 to Trusted 90 and port 4
  to untagged Management 99. Port 4 also carries [tagged VLANs
  30 and 40][tags] for Proxmox VMs. [Port 7 is disabled][ports].
- [Manifest tests][cases] cover [validation][rules] of malformed
  subnets, duplicate VLAN IDs and null DHCP range endpoints.
- Review PR #9’s module renames (`50b475f`) before reuse. They
  were absent at `b112e27` (home files matched `5466dd6`). Keep
  module boundaries unless a concrete problem warrants a change.

## Firewall rules and NAT

On 2026-12-29 the owner approved the [firewall change](access.md)
for offline checks and disposable CHR guests only.

**Connections, tried outside the repository at `608a1b0`.**
On two CHR 7.24.8 guests all 697 connections matched the approved
rules, also after OpenTofu had repaired six manual changes.
We used ten stand-ins across seven VLANs and one on the internet
side, which saw only the WAN address as the source.

The [lab now checks traffic][traffic] after apply. See
[Test the policy](access.md#test-the-policy) for the checks
that still need real devices.

**Why the lab waits.** RouterOS marks new rules `invalid` until
they take effect, about 0.9 seconds after apply in the trial.
With a wrong administration rule the next plan finished in
0.6 seconds with no changes, then OpenTofu lost access. The
[lab][apply] now waits for that flag to clear on every filter
rule.

An interface list has no such flag. RouterOS held back later
changes to it for 1.1 seconds, and once the lab checked too early
and missed Guests on the list. It now waits two more seconds.

**Results at `608a1b0`.** We used clean or disposable copies.
Nothing was skipped. Offline, 20 manifests, 305 component tests
(195 lab), 378 runner self-tests and 38 OpenTofu tests passed.
All 13 lab scenarios passed in 99 seconds. The first plan showed
exactly 6 unchanged imports and 55 additions.

Each planted mistake below used its own guest.

| Mistake | The lab reports |
| --- | --- |
| Administration rule for the wrong address | `reason=deadline` |
| Drop rule before the accept rules | `reason=deadline` |
| Rule that RouterOS never uses | `reason=deadline` |
| Misspelled field or a device without a stand-in | `reason=plan failed` |
| NAT on an interface that doesn’t exist | `reason=apply failed` |

**Access by MAC address, checked at `b074074`.** On disposable CHR
7.24.8 guests on 30 December 2026, every VLAN and the WAN first saw
MNDP, CDP and LLDP and got replies from MAC Telnet, WinBox and ping.
With the change only MAC WinBox from Trusted answered. It still did
when a rule dropped all input. In 35 seconds of listening we heard
only MNDP, and only on port 3.

The lab named all ten mistakes we planted, such as Guests or the WAN
on the list, MAC ping left on and the module not called. We repeated
the check 80 times on three guests without a false alarm. All 13
scenarios passed in 104 seconds. The first plan showed exactly
6 unchanged imports and 61 additions. Offline, 19 manifests, 298
component tests (210 lab), 378 runner self-tests and 39 OpenTofu
tests passed.

## Owner decisions

On 21 December 2026 the owner agreed to the DNS and certificate
proposals and authorised documentation only for that handoff.
The owner later agreed to resume WI-0004 with offline validation
and a fixture review. **Any live work requires explicit owner
approval.**

| Topic | Decision |
| --- | --- |
| Personal access | All published applications, including Home Assistant settings and MQTT. Keep infrastructure administration and private backends closed. |
| IoT | Allow outbound internet. Isolate peers. Try pairing with isolation on before considering any exception. |
| Workstation | Linux and Windows share Trusted 90 on port 3. Keep port 7 disabled. No Gaming VLAN. |
| Recovery | Prove a repeatable rebuild from repository inputs. Keep network recovery independent of both vault services. |
| DNS and certificates | Use Cloudflare over HTTPS and local records. The router retrieves renewals from `vm-identity`. |
| Operations | Prioritise traffic by purpose without fixed caps. Check the stable channel daily at 06:00 Prague time and install automatically. |

Port 3 stays on Trusted permanently. The earlier proposals for
wired 802.1X to switch workstation VLANs and for recovery on
port 7 are out of scope. Wi-Fi authentication remains separate.

## Open questions

Resolve each before implementing the affected part.

- Which earlier RouterOS changes should return? Which addresses
  and ports serve each application, MQTT broker and backup job?
- How will port 3 keep a working login during the handoff from
  factory settings? Which free address on Trusted should we
  reserve for manual recovery without DHCP?
- How will a replacement router recover identities and reconcile
  OpenTofu state without trusting stale resource IDs?
- Which certificate delivery endpoint and credentials will the
  router use? How will it recover valid time and administrative
  access after an offline reset with expired certificates?
- Which collector receives logs and metrics? Decide alert delivery,
  retention and what history can be lost during an outage.
- Confirm final Wi-Fi names, how Personal Wi-Fi accounts are managed
  and which devices must work without Enterprise Wi-Fi.

## Deferred work

Keep these ideas separate from the first working LAN.

- Keep traffic prioritisation, monitoring and certificate
  automation off the critical path wherever practical.
- Tailscale routing, remote permissions and client DNS. Reuse local
  URLs remotely without granting Trusted access automatically.
  Separate policy and state in `infrastructure/network/tailscale/`
  beside `sites/` remain a proposal. Route advertisements are unknown.
- Public application isolation and individual Cloudflare Tunnel
  routes. No service is public by default.
- Managing Wi-Fi networks with OpenTofu remains a proposal.
- Expansion of the bootstrap tool to servers or bare metal.
- Optional guest portal on the MikroTik. Guests scan a Wi-Fi QR
  code, see a playful “Nice try” page and enter an individual code.
  Explore binding it to the first device. A changing or copied MAC
  makes that imperfect. Expiry and revocation policy remain open.
- IPv6 deployment after confirming ISP support. Revisit more VLANs,
  dedicated DNS filtering, game-specific openings and bandwidth
  shaping only when a concrete need appears.

## Acceptance checks

Run disruptive cases in a safe test environment. Keep the results,
revision and any unverified behaviour with this work item.

- [ ] [Rebuild offline and retry an interrupted run](recovery.md#prove-the-rebuild).
- [ ] [Check Trusted access and recovery on port 3](access.md#test-the-workstation-port).
- [ ] [Check permitted and denied connections](access.md#test-the-policy).
- [ ] [Verify addressing, DNS, time and certificate renewal](services.md#test-the-services).
- [ ] [Check monitoring and performance under load](services.md#test-monitoring-and-prioritisation).
- [ ] [Exercise lockout recovery and an update](recovery.md#test-maintenance).
- [ ] Review the implementation against the agreed design, record
      unresolved findings and obtain owner approval before rollout.

[home]: ../../../../../../infrastructure/network/sites/home/
[system]: access.md#protect-the-router
[traffic]: ../../../../../../tools/lab/README.md#check-traffic
[apply]: ../../../../../../tools/lab/README.md#apply-the-saved-plan
[validation]: https://github.com/pikachuface/magnum-opus-archive/pull/29
[fixtures]: https://github.com/pikachuface/magnum-opus-archive/pull/43
[ap]: access.md#connect-the-ports
[adoption]: recovery.md#recover-the-access-point
[offline]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
[wiring]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#review-changes-to-module-inputs
[rules]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/validation.tf
[cases]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/tests/manifests.tftest.hcl
[topology]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/tests/topology.tftest.hcl
[tags]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/vlans.tf
[lab]: recovery.md#prove-the-rebuild
[root]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/main.tf
[loader]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/vlans.tf
[vlans]: ../../../../../../infrastructure/network/sites/home/vlans/
[servers]: ../../../../../../infrastructure/network/sites/home/vlans/servers.yaml
[bridge]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[ports]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/ports.tf
