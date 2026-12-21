# Ports, authentication and firewall rules

Use this [home network design](README.md) to decide who may start
a connection and where to enforce that decision.

<details open>
<summary><strong>Contents</strong></summary>

- [Connect the ports](#connect-the-ports)
- [Choose workstation access](#choose-workstation-access)
- [Connect wireless clients](#connect-wireless-clients)
- [Protect the router](#protect-the-router)
- [Route between VLANs](#route-between-vlans)
- [Handle internet traffic](#handle-internet-traffic)
- [Test the workstation and recovery ports](#test-the-workstation-and-recovery-ports)
- [Test the policy](#test-the-policy)

</details>

## Connect the ports

Compare the target below with the tracked [port names][ports],
[untagged assignments][bridge] and [tagged membership][tags].
Keep bridge VLAN filtering and ingress filtering enabled.

| Port | Purpose | Untagged traffic | Tagged VLANs |
| --- | --- | --- | --- |
| 1 | WAN | ISP handoff | No LAN VLANs |
| 2 | UniFi UAP-AC-Lite | Reject in normal operation | 10, 20, 30, 50, 99 |
| 3 | Dual-boot workstation | Personal 10 or Trusted 90 via 802.1X | Reject client VLAN tags |
| 4 | Proxmox | Management 99 | 30, 40 |
| 5, 6 and SFP+ | Spare | Disabled | None |
| 7 | Physical recovery | Trusted 90 | Reject client VLAN tags |
| 8 | Work laptop | Work 50 | Reject client VLAN tags |

Keep the router's bridge interface in the VLANs it routes.
Preserve untagged Proxmox bootstrap access. Update the [AP setup
notes][ap-notes] when the [tagged-only AP link](recovery.md#recover-the-access-point)
is implemented. A missing Wi-Fi tag must never put visitors on
Personal. A device able to send tags on that cable could still
reach permitted VLANs, so physical access matters.

## Choose workstation access

Use [wired 802.1X][dot1x] on port 3 with local [RADIUS User
Manager][radius] on the RB5009. The router must be able to
authenticate Linux with Proxmox offline.

| Situation | Required result |
| --- | --- |
| Linux starts normally or Windows boots | Personal (10) |
| No reply, rejected credentials or unavailable RADIUS | Personal (10) |
| Linux manually selects Trusted and authenticates with EAP-TLS | Trusted (90) |
| User returns to Personal or reboots into Windows | Lose Trusted access |

Both operating systems share a network card. Never use its MAC
address to grant Trusted access. Reserve the workstation address
`10.10.90.10` on VLAN 90. Use separate Linux wired profiles and
keep the certificate key and saved passphrase on LUKS-protected
storage. The owner chose manual activation without another prompt.

Try a two-second retry interval. Three unanswered requests
give about six seconds before fallback. A rejection and a RADIUS
timeout are distinct cases. Test late authentication, DHCP renewal
and session teardown separately. Existing connections may break
when the address changes.

Leave port 7 enabled and normally unplugged. Anyone with physical
access gets Trusted privileges without 802.1X. Local credentials
still protect administrative services. Reserve a free manual address
in `10.10.90.0/24` for recovery when DHCP is down.

## Connect wireless clients

Keep the four Wi-Fi networks separate. `Home` is a proposed name
for Personal. Retain the manifest identifiers until naming is settled.

| VLAN | Intended clients | Sign-in and isolation |
| --- | --- | --- |
| Personal 10 | Household and invited friends | WPA2-Enterprise with an individual account per person |
| Guests 20 | Internet-only visitors | Shared password and client isolation for now |
| Home Automation 30 | IoT devices | WPA2 with a separate [private pre-shared key][ppsk] per device and client isolation |
| Work 50 | Employer-managed devices | Separate Wi-Fi password |

Prefer local RADIUS accounts for Personal so a server outage does
not prevent joining Wi-Fi. Allow one person to use multiple devices.
Confirm the account source, server certificate validation and session
limits. Personal credentials must never grant Trusted access on
port 3. Keep the workstation certificate separate from SSH keys.

A private pre-shared key allows individual revocation. It does
not prove which device used the password. Keep the keys encrypted.
Start with [UniFi client isolation][isolation] for Guests and IoT.
The router cannot filter traffic switched locally by an AP. Also
check wired peers and any future second AP.

Try pairing the Tapo P100 and L920 from the phone with isolation
enabled. No permanent phone exception. If pairing fails, identify
which step needs direct access before proposing a temporary change.

## Protect the router

Handle traffic addressed to the MikroTik in the input chain.
Permit [basic network services](services.md#serve-each-vlan) on
the relevant interfaces. Keep DHCP discovery working before the
client has an address.

For IP administration require **all three** conditions.

- Ingress is `vlan-trusted`.
- Source belongs to `10.10.90.0/24`. The entire VLAN qualifies.
- Destination is the Management gateway `10.10.99.1`.

| Service | TCP port | Access |
| --- | --- | --- |
| SSH | 22 | Public key authentication only |
| WebFig | 443 | HTTPS with a verified certificate |
| WinBox | 8291 | Local administrator login |
| API-SSL | 8729 | TLS with a verified certificate |

Require TLS 1.2 or newer for HTTPS and API-SSL. Disable Telnet,
FTP, plain HTTP and the unencrypted API. Use distinct local accounts
for the administrator and OpenTofu. Give automation only the
permissions its actual API transport requires. Check whether it
uses REST over HTTPS or the native API before assigning permissions.
Verify the replacement administrator and recovery login before
disabling the default `admin` account. Keep logins independent of
RADIUS and leave credential values out of the repository.

[MAC WinBox][mac] bypasses IP filtering. Restrict it and MikroTik
neighbour discovery (MNDP) to Trusted. Exclude the whole bridge
and the physical workstation port from the discovery allowlist.
Disable MAC Telnet, MAC ping, CDP and LLDP. Test MAC access on
both profiles and port 7 before relying on it for recovery.

Allow ping to each VLAN's own gateway. Restrict RADIUS requests
to the AP and local authenticator. Define a separate narrow input
rule if the [monitoring proposal](services.md#collect-logs-and-metrics)
is adopted. End both input and forwarding with explicit denial.

## Route between VLANs

Apply the following policy to **new** forwarded connections.
Permit established replies and necessary related traffic. Drop
invalid traffic. Match ingress, source network, destination and
service. A shared port number such as TCP 443 cannot distinguish
an application from an administration interface.

| Source | Allowed destinations beyond basic network services |
| --- | --- |
| [Personal 10][personal] | Internet and all explicitly published application endpoints |
| [Guests 20][guests] | Internet only |
| [Home Automation 30][iot] | Internet at all times, required Home Assistant and MQTT endpoints |
| [Servers 40][servers] | Internet. Home Assistant at `10.10.40.12` may reach all of VLAN 30. Other internal connections need explicit exceptions. |
| [Work 50][work] | Internet only |
| [Trusted 90][trusted] | Internet and all internal VLANs. Router input still follows the separate policy above. |
| [Management 99][management] | Outbound HTTP and HTTPS for updates, plus named infrastructure dependencies |

Include Home Assistant settings, dashboards and APIs, MQTT, direct
3D printing and published applications such as Jellyfin, Bitwarden
and Authentik for Personal. Keep database and cache ports, OpenBao,
SSH, Kubernetes administration, Proxmox VE, Proxmox Backup Server,
UniFi administration and RouterOS management closed to Personal.
Where one endpoint serves several roles, enforce them in the
application too. Do not grant an entire host for one application.

By default, no other VLAN initiates connections to Trusted.
Account for the [AP's controller connection](recovery.md#recover-the-access-point).
Allow the required backup traffic from Proxmox `10.10.99.10`
to `10.10.40.11` once the exact endpoints are confirmed. Keep
same-VLAN server restrictions in host firewalls and Kubernetes
network policies where needed.

Preserve essential ICMP errors, including fragmentation needed
and time exceeded. Allow Trusted to ping internal devices. Deny
other inter-VLAN echo requests by default.

## Handle internet traffic

Start IPv4-only. Block unsolicited WAN connections and WAN ping.
Use source NAT only for internet-bound IPv4 traffic. Start without
port forwards. Keep UPnP and NAT-PMP off. Investigate actual game
connectivity failures individually. Keep management services
private and leave WAN ports closed for certificate issuance.

Do not request or advertise IPv6 prefixes. Block IPv6 forwarding
and administrative access, including management over link-local
addresses. Revisit IPv6 filtering and required ICMPv6 together
before enabling routed IPv6.

**Proposed layout.** Keep `input.tf`, `forward.tf` and `nat.tf`
in the [firewall module][firewall]. Define and verify explicit
[RouterOS rule order][filter] independently of filenames. Review
the effective order after every change, including FastTrack.

## Test the workstation and recovery ports

Start with the same Ethernet cable and the same network card.

1. Boot Linux on Personal. Wait past fallback, select Trusted
   and check that DHCP supplies `10.10.90.10`. Open a new
   administrator session to `10.10.99.1`.
2. Return to Personal. Repeat with a warm reboot directly from
   Trusted into Windows, including a reboot without a link drop.
   Verify Windows never inherits access, even briefly. Try IP and
   MAC WinBox, a manually chosen Trusted IP and a client VLAN tag.
3. Try no response, invalid credentials, a valid Personal Wi-Fi
   account and unavailable RADIUS separately. Require Personal
   access only. Retry Linux authentication after recovery.
4. Disable DHCP and RADIUS in the test setup. Use port 7 with a
   manual address. Verify local login, MAC recovery and Proxmox
   bootstrap access. Recheck after a cold start.

## Test the policy

Repeat the checks with real clients and fresh connections.

- On Personal, configure a Home Assistant automation, reach MQTT
  and submit a print. Verify that database, router and hypervisor
  administration remain unreachable from the same client.
- On Work and Guests, browse the internet and resolve an internal
  hostname. The matching private service must remain unreachable.
  Two visitors must not discover or reach each other.
- Pair and operate the IoT devices. Verify peer isolation, internet
  access and Home Assistant control in both required directions.
  Try an unsolicited connection from a different server to IoT.
- Verify Proxmox backup access and ordinary network recovery.
  Deny unrelated Management traffic and unsolicited connections
  into Trusted.
- From the WAN, check that no private service, router management,
  DNS resolver or echo responder is exposed. Verify the same
  boundaries cannot be crossed using IPv6.

[ports]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/ports.tf
[bridge]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[tags]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/vlans.tf
[ap-notes]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md
[personal]: ../../../../../../infrastructure/network/sites/home/vlans/personal.yaml
[guests]: ../../../../../../infrastructure/network/sites/home/vlans/guests.yaml
[iot]: ../../../../../../infrastructure/network/sites/home/vlans/home-automation.yaml
[servers]: ../../../../../../infrastructure/network/sites/home/vlans/servers.yaml
[work]: ../../../../../../infrastructure/network/sites/home/vlans/work.yaml
[trusted]: ../../../../../../infrastructure/network/sites/home/vlans/trusted.yaml
[management]: ../../../../../../infrastructure/network/sites/home/vlans/management.yaml
[firewall]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/firewall/
[filter]: https://manual.mikrotik.com/docs/firewall-and-quality-of-service/firewall/filter/
[dot1x]: https://manual.mikrotik.com/docs/authentication-authorization-accounting/dot1x/
[radius]: https://manual.mikrotik.com/docs/authentication-authorization-accounting/user-manager/
[mac]: https://manual.mikrotik.com/docs/management-tools/mac-server/
[ppsk]: https://help.ui.com/hc/en-us/articles/29887064407319-Using-PPSK-RADIUS-for-Multiple-VLANs-On-an-SSID-in-UniFi-Network
[isolation]: https://help.ui.com/hc/en-us/articles/18965560820247-Implementing-Network-and-Client-Isolation-in-UniFi
