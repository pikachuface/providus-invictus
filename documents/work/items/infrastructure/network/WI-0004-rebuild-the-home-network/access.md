# Ports, authentication and firewall rules

Use this [home network design](README.md) to decide who may start
a connection and where to enforce that decision.

**In the code, not yet on the RB5009.** Each VLAN can ping its
gateway and reach the internet (Management only on TCP 80 and
443). Trusted can reach any routed destination and administer
`10.10.99.1` on TCP 22, 443 and 8291. Home Assistant can reach
all of Home Automation. The firewall drops other new IP
connections. No port forwards. To allow more, [add a rule][add].

**Still open.** On CHR, [MAC Telnet and MAC WinBox][mac-access]
answered Guests, IoT, Work and the WAN despite the firewall.

**Blocked until their rules exist.** Personal’s applications,
Home Automation’s access to Home Assistant and MQTT, Proxmox
backups and the AP’s controller connection. Confirm their
addresses and ports first. DHCP, DNS, mDNS, NTP and RADIUS rules
come with those services. Until then no VLAN gets DNS or time
from the router. Management can’t use outside DNS either, so its
updates by host name fail.

<details open>
<summary><strong>Contents</strong></summary>

- [Connect the ports](#connect-the-ports)
- [Use the workstation port](#use-the-workstation-port)
- [Connect wireless clients](#connect-wireless-clients)
- [Protect the router](#protect-the-router)
- [Route between VLANs](#route-between-vlans)
- [Handle internet traffic](#handle-internet-traffic)
- [Firewall decisions](#firewall-decisions)
- [Test the workstation port](#test-the-workstation-port)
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
| 3 | Workstation and recovery | Trusted 90 | Reject client VLAN tags |
| 4 | Proxmox | Management 99 | 30, 40 |
| 5, 6, 7 and SFP+ | Spare | Disabled | None |
| 8 | Work laptop | Work 50 | Reject client VLAN tags |

Keep the router's bridge interface in the VLANs it routes.
Preserve untagged Proxmox bootstrap access. See the [AP setup
notes][ap-notes] for normal operation and the separate proposal
for [factory adoption](recovery.md#recover-the-access-point).

A missing Wi-Fi tag must never put visitors on Personal. A device
able to send tags on that cable could still reach permitted VLANs,
so physical access matters.

## Use the workstation port

Once configured, port 3 places untagged traffic on **Trusted 90**. Linux,
Windows and any other device plugged into that port get the same
network access. Administrative services still require credentials.

Reserve `10.10.90.10` for the workstation's shared Ethernet adapter.
Keep the cable on port 3 throughout [a rebuild](recovery.md#prove-the-rebuild).

**If DHCP fails**, use a separate reserved address on Trusted with
a `/24` prefix. Route `10.10.99.0/24` through `10.10.90.1` to reach
the router and Proxmox on Management.

## Connect wireless clients

Keep the four Wi-Fi networks separate. `Home` is a proposed name
for Personal. Retain the manifest identifiers until naming is settled.

| VLAN | Intended clients | Sign-in and isolation |
| --- | --- | --- |
| Personal 10 | Household and invited friends | WPA2-Enterprise with an individual account per person |
| Guests 20 | Internet-only visitors | Shared password and client isolation for now |
| Home Automation 30 | IoT devices | WPA2 with a separate [private pre-shared key][ppsk] per device and client isolation |
| Work 50 | Employer-managed devices | Separate Wi-Fi password |

Prefer local [RADIUS accounts][radius] for Personal so a server
outage does not prevent joining Wi-Fi. Allow one person to use
multiple devices. Confirm the account source, server certificate
validation and session limits. Wi-Fi credentials must never grant
Trusted access.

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
| WebFig and REST | 443 | HTTPS with a verified certificate |
| WinBox | 8291 | Local administrator login |

Require TLS 1.2 or newer on `www-ssl`. Disable Telnet, FTP, plain
HTTP and both binary API services (`api` and `api-ssl`).

Use distinct local accounts for the administrator and OpenTofu.
Give OpenTofu only the rights it needs. Planning requires read
access. Applying also requires write access. [REST requires both
API rights][rest]. Leave `web` off so the account can’t use WebFig.
See [console.rsc][script] for the current rights.

Verify the replacement administrator and recovery login before
disabling the default `admin` account. Keep logins independent of
RADIUS and leave credential values out of the repository.

**[MAC access][mac] bypasses the IP firewall.** With all rules
active, CHR 7.24.8 answered MAC Telnet and MAC WinBox from
Guests, IoT, Work and the WAN. It also announced itself on every
VLAN and the WAN over MikroTik neighbour discovery (MNDP), CDP
and LLDP. Limiting all of this to Trusted worked in a separate
trial. Ten seconds later Guests got no answer from MAC Telnet
or MAC WinBox, while MAC WinBox still answered the workstation.

The settings below aren’t in the code yet and need separate
approval. Restrict MAC WinBox and MNDP to Trusted. Exclude the
whole bridge and the physical workstation port from the
discovery allowlist. Disable MAC Telnet, MAC ping, CDP and LLDP.
Test MAC access on port 3 before relying on it for recovery.

Allow ping to each VLAN's own gateway. Accept Wi-Fi RADIUS requests
only from the AP. If you adopt the [monitoring proposal](services.md#collect-logs-and-metrics),
give the collector its own narrow input rule. End both input and
forwarding with explicit denial.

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

## Firewall decisions

- **Without IPv6 rules**, Guests and WAN clients reached SSH,
  HTTPS and WinBox on CHR’s link-local addresses. Two drop
  rules blocked those connections. We [disabled IPv6][ipv6]
  instead because that leaves nothing to filter.
- **[`masquerade`][nat]** picks up the current WAN address.
  With fixed `src-nat` we’d have to pass that address to the
  firewall. If the WAN link drops, masqueraded connections
  must start again.
- **[Rule order][order].** OpenTofu puts established and related
  traffic first in each chain, then permits only listed new
  connections. [Invalid packets][filter] reach the final drop
  without a separate rule.
- **No FastTrack.** It bypasses queues we plan to use to
  [prioritise traffic](services.md#prioritise-traffic).
  Reconsider if routing is too slow.

## Test the workstation port

Check that administration works independently of Wi-Fi and the servers.

1. Boot Linux and Windows in turn on port 3. Verify both get
   `10.10.90.10` and can reach `10.10.99.1`. Confirm a fresh
   administrator login from Linux with RADIUS offline.
2. Verify port 3 rejects client VLAN tags and port 7 stays disabled
   after provisioning and a cold start.
3. In the lab, stop DHCP and start without a cached lease or routes.
   Set the manual address and route on port 3. Verify a fresh login
   to `10.10.99.1`. Test MAC WinBox separately.
4. With Proxmox running and its VMs stopped, verify access to
   `10.10.99.10` using the same manual settings.

## Test the policy

The [lab][traffic] checks VLAN gateway access, IPv4 connections
to and through CHR and source NAT. On **port 2** it plays the AP
and checks which [tags](#connect-the-ports) get a gateway reply.
It can’t tell you which tags the real AP sends or whether it
isolates clients.

With owner approval, check the [AP settings][ap-notes] and use
real devices and fresh connections for the following checks.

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

[traffic]: ../../../../../../tools/lab/README.md#check-traffic
[rest]:
  ../../provisioning/WI-0007-rehearse-infrastructure-provisioning-locally/router-os.md#why-rest
[script]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/first-run/console.rsc
[ports]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/variables.tf
[bridge]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[tags]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/vlans.tf
[ap-notes]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#access-point-on-port-2
[personal]: ../../../../../../infrastructure/network/sites/home/vlans/personal.yaml
[guests]: ../../../../../../infrastructure/network/sites/home/vlans/guests.yaml
[iot]: ../../../../../../infrastructure/network/sites/home/vlans/home-automation.yaml
[servers]: ../../../../../../infrastructure/network/sites/home/vlans/servers.yaml
[work]: ../../../../../../infrastructure/network/sites/home/vlans/work.yaml
[trusted]: ../../../../../../infrastructure/network/sites/home/vlans/trusted.yaml
[management]: ../../../../../../infrastructure/network/sites/home/vlans/management.yaml
[add]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#firewall-rules
[mac-access]: #protect-the-router
[ipv6]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/firewall/ipv6.tf
[order]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/firewall/filter.tf
[filter]: https://manual.mikrotik.com/docs/firewall-and-quality-of-service/firewall/filter/
[nat]: https://manual.mikrotik.com/docs/firewall-and-quality-of-service/firewall/nat/
[radius]: https://manual.mikrotik.com/docs/authentication-authorization-accounting/user-manager/
[mac]: https://manual.mikrotik.com/docs/management-tools/mac-server/
[ppsk]: https://help.ui.com/hc/en-us/articles/29887064407319-Using-PPSK-RADIUS-for-Multiple-VLANs-On-an-SSID-in-UniFi-Network
[isolation]: https://help.ui.com/hc/en-us/articles/18965560820247-Implementing-Network-and-Client-Isolation-in-UniFi
