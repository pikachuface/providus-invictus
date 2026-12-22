---
status: planned
---

# Rebuild the home network (WI-0004)

Recover the MikroTik RB5009UG+S+IN from factory defaults with one
command on the Linux workstation. Keep local networking, DNS and
administration available when the internet or the servers are down.

**Core design agreed. Implementation and live verification are pending.**
Prove a fresh login on **port 3** before enabling default-deny rules.
There is no separate recovery port.

<details open>
<summary><strong>Contents</strong></summary>

- [Resume the work](#resume-the-work)
- [Repository baseline](#repository-baseline)
- [Owner decisions](#owner-decisions)
- [Open questions](#open-questions)
- [Deferred work](#deferred-work)
- [Acceptance checks](#acceptance-checks)

</details>

## Resume the work

Use these three parts of the same work item to find the decision
behind a change. Each marks proposals and unresolved details.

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

**Next up is Proxmox recovery and provisioning.** Keep Proxmox
reachable on port 4 with the VMs offline. The Kubernetes VMs will
run **Talos Linux** on VLAN 40. The [server manifest][servers] still
uses K3s names. Revisit those names when provisioning the VMs.

## Repository baseline

The [home VLANs and RouterOS configuration][home] at `b112e27`
matched `origin/main` at `5466dd6` when checked. The live router,
access point (AP) and advertised routes remain unverified.

- [The RouterOS root][root] wires switching and routing. The
  [VLAN loader][loader] reads seven [manifests][vlans]. DHCP,
  operational DNS, firewall and system policies still need wiring.
- The [bridge][bridge] already assigns port 3 to Trusted and
  [port 7 is disabled][ports]. Port 2 still accepts untagged
  Personal traffic. The target AP link uses tagged traffic only.
- Earlier review reported that the seven manifests passed offline
  checks. Six DHCP reservations still have placeholder MACs.
  Cover malformed subnets, duplicate VLAN IDs and null DHCP range
  endpoints before relying on validation.
- PRs #9 and #10 merged into earlier parent branches. The module
  renames (`50b475f`) and DHCP validation, service wiring and
  interface output (`f391789`) were outside that main baseline.
  Review what to reuse before duplicating or restoring either
  change. Retain the current module boundaries unless a concrete
  problem warrants changing them.

## Owner decisions

On 21 December 2026 the owner agreed to the DNS and certificate
proposals and asked for this handoff. Use the latest decisions
below where they supersede earlier alternatives.

| Topic | Decision |
| --- | --- |
| Personal access | All published applications, including Home Assistant settings and MQTT. Keep infrastructure administration and private backends closed. |
| IoT | Allow outbound internet. Isolate peers. Try pairing with isolation on before considering any exception. |
| Workstation | Linux and Windows share Trusted 90 on port 3. Keep port 7 disabled. No Gaming VLAN. |
| Recovery | Prove a repeatable rebuild from repository inputs. Keep network recovery independent of both vault services. |
| DNS and certificates | Use Cloudflare over HTTPS and local records. The router retrieves renewals from `vm-identity`. |
| Operations | Prioritise traffic by purpose without fixed caps. Check the stable channel daily at 06:00 Prague time and install automatically. |

The owner authorised documentation only. Review and approve the
proposed changes before implementation.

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

- Dedicated recovery on port 7 and dynamic workstation VLANs using
  wired 802.1X. Wi-Fi authentication remains a separate decision.
- Tailscale routing, remote permissions and client DNS. Reuse local
  URLs remotely without granting Trusted access automatically.
  Separate policy and state in `infrastructure/network/tailscale/`
  beside `sites/` remain a proposal. Route advertisements are unknown.
- Public application isolation and individual Cloudflare Tunnel
  routes. No service is public by default.
- UniFi environment provisioning and expansion of the bootstrap
  tool to servers or bare metal.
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
[root]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/main.tf
[loader]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/vlans.tf
[vlans]: ../../../../../../infrastructure/network/sites/home/vlans/
[servers]: ../../../../../../infrastructure/network/sites/home/vlans/servers.yaml
[bridge]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[ports]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/ports.tf
