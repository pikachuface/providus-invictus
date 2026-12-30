# Network services

Keep the [home network](README.md) usable when the WAN, identity
VM or monitoring system is unavailable.

<details open>
<summary><strong>Contents</strong></summary>

- [Serve each VLAN](#serve-each-vlan)
- [Resolve private and public names](#resolve-private-and-public-names)
- [Try ad blocking](#try-ad-blocking)
- [Renew certificates](#renew-certificates)
- [Collect logs and metrics](#collect-logs-and-metrics)
- [Prioritise traffic](#prioritise-traffic)
- [Test the services](#test-the-services)
- [Test monitoring and prioritisation](#test-monitoring-and-prioritisation)

</details>

## Serve each VLAN

Use the [VLAN manifests][manifests] for address pools, gateways
and reservations. Each subnet is `10.10.<VLAN>.0/24` with the router
at `.1`. Each VLAN uses its own gateway for DNS and time.

| VLAN | DHCP allocation |
| --- | --- |
| 10 Personal | Dynamic pool and reservations |
| 20 Guests | Dynamic pool |
| 30 Home Automation | Dynamic pool and reservations |
| 40 Servers | Reservations only, including Home Assistant |
| 50 Work | Dynamic pool |
| 90 Trusted | Reservations only, including the workstation |
| 99 Management | Reservations only, including the AP |

Use [static-only DHCP][dhcp] where dynamic allocation is off.
Keep manually addressed hosts such as Proxmox and `vm-identity`
static. A DHCP reservation alone grants no access rights.

On 30 December 2026 the owner approved [DHCP][code] on each VLAN.
Keep the default 30-minute leases and address conflict checks.
See [Addresses for devices][devices] and the [lab checks][lab].

- **No DHCP rule.** On disposable CHR 7.24.8 guests that day,
  requests, renewals and releases worked while the input chain
  dropped them. Input rules can’t restrict DHCP.
- **Manual changes.** The next plan caught changed ranges, gateways,
  DNS and time servers, reserved addresses and disabled servers or
  reservations. It missed lease time changes and added objects.

**Checked at `b653545`.** All 113 lab checks behaved as designed, 17 of
them for DHCP. The lab named or stopped 14 planted mistakes. It
can’t see a range that starts too early or a reservation without
its VLAN. The offline test (now `services`) catches both. In 78
repeats on three guests there was no false alarm.

On 30 December 2026 the owner approved Cloudflare for DNS and NTP.
The router [gets time by IP][time] from two servers so it can check
certificates before DNS works. It never shares its [own clock][ntp]
until synchronised. After an offline restart it gives no usable
time. Clients may use outside servers where policy permits.

## Resolve private and public names

Every VLAN, Guests included, can resolve [home names][names] offline.
DHCP supplies `home.filip-gajdusek.com`. Clients that append it can
use `proxmox` or `home-auto`. Addresses can stay cached for five
minutes. [Policy](access.md#route-between-vlans) decides who can
connect.

The UniFi controller runs on the workstation only while configuring
the AP. A new AP looks for it as `unifi`. Add that name together
with the firewall rule it needs.

RouterOS answers only IPv4 and reverse lookups from an A record.
It would send other queries like IPv6 lookups to the internet.
For the whole home domain and all `10.10.` addresses, [forwarding
records][dns-file] direct them to a route that drops them. Empty
replies save up to ten seconds offline. `NXDOMAIN` hid real names too.

**Public names.** The router sends public queries encrypted to
[Cloudflare][cloudflare] at `https://1.1.1.1/dns-query` and verifies
its certificate. The owner chose it although Quad9 needs no extra
roots. On 30 December 2026 the root was `SSL.com TLS ECC Root CA
2022`. Three [spares][roots] cover SSL.com and Google Trust Services.

**No fallback.** A wrong clock, unknown issuer or unreachable
resolver can [stop uncached public lookups][failure]. Home names
and administration by address still work.

**Naming decision, 30 December 2026.** Public services get one label
before `filip-gajdusek.com`, such as `vaultwarden`. Cloudflare’s
[free TLS][coverage] covers no more. Home and private VPN names may
have more, such as `proxmox.home`. Publishing services through
[Cloudflare Tunnel][tunnel] is an idea. No public service is approved.

Keep home and private VPN addresses out of public DNS.

**Proposed mDNS.** Use [the repeater][dns] on Personal and Servers.
Allow IPv4 mDNS to the router on UDP 5353 on those interfaces.
The later IoT isolation decision supersedes the earlier three-VLAN
proposal. Leave VLAN 30 out of the shared repeater. Home Assistant
may need explicit device addresses. Discovery grants no permission
to connect.

## Try ad blocking

Start with one conservative [RouterOS adlist][adlist]. Size the
DNS cache for the list and ordinary queries. Keep ordinary DNS
available by disabling or removing the list. Do not redirect
clients' own DNS requests during this trial.

A temporary ten-minute pause helps diagnose a broken application.
No client DNS change should be needed. A single OpenTofu switch
is a proposal. Defer Pi-hole until there is a specific need for
another service.

## Renew certificates

Run central issuance on `vm-identity` (`10.10.40.10`) alongside
LLDAP, authentik and OpenBao. The owner intends to run OpenBao as
a static pod there. The VM's own provisioning is separate work.

1. Use [Let's Encrypt DNS-01][acme] with Cloudflare. The ACME
   client on `vm-identity` needs no inbound WAN ports. It must check
   its challenge records at public name servers because the router
   finds none under `home`.
   Encrypt the DNS API token at rest with SOPS and age. Limit it to
   the issuer and zone. It can change public records there.
2. Issue separate certificates for infrastructure hosts. Consider
   a wildcard only for services sharing a reverse proxy.
3. The MikroTik retrieves only its own renewal from `vm-identity`
   over [authenticated HTTPS][fetch] with server validation.
   Do not grant the VM router administration. Specify delivery
   credentials, key handling, chain checks and safe replacement
   before implementation.
4. Verify the name `router.home.filip-gajdusek.com` against the
   certificate on `www-ssl`, [shared by WebFig and REST][https].
   The firewall matches `10.10.99.1`. Make
   [certificate selection][certificates] part of renewal.
   Keep the working certificate available
   until the replacement passes a fresh connection test. The
   renewal path must work while the workstation is off.
   With the public certificate, OpenTofu must connect by this
   name and trust the public root in `router_ca_file` instead
   of the router’s own certificate.

Each service keeps its certificate locally. Issuance needs internet
access, but an outage must leave existing valid certificates usable
until expiry. Preserve local SSH and recovery access independently.
Check expiry and failed renewals. A factory reset needs its own
[offline bootstrap path](recovery.md#start-with-a-reset-router).

## Collect logs and metrics

Send selected logs to Loki and metrics to Prometheus. Collect
failed logins, denied management attempts, RADIUS failures and
configuration changes. Avoid routine DNS query logs and a log
entry for every dropped internet packet.

**Proposed collector.** Grafana Alloy can receive [syslog][syslog]
and expose [SNMP metrics][snmp-exporter]. Keep a small in-memory
router log for outages. Choose the collector address, transport,
retention and alert destination before adding firewall rules.

- Router to collector for selected logs.
- Collector to router input on UDP 161 only, if using
  [SNMPv3][snmp]. Require authenticated, encrypted, read-only
  access from that collector. Remove default public access.
- Keep monitoring independent of interactive management. A local
  buffer alone does not guarantee replay after collector downtime.

## Prioritise traffic

Prioritise recognisable gaming, voice calls and video meetings
across VLANs. Give ordinary traffic, including bulk downloads,
normal priority. Preserve native LAN speed. No fixed caps for
Work, guests or other devices.

The owner observed about 600 Mbps in both directions and peaks
near 1 Gbps. These observations do not establish an ISP limit.
Keep classification simple. Verify [queue behaviour][queues]
with FastTrack and under load. The router cannot prioritise
packets already waiting at an upstream bottleneck.

## Test the services

**Disposable CHR 7.24.8 guests, 30 December 2026.** One lookup at
Cloudflare’s real resolver took 0.08 seconds with the roots and
failed without them. With two stand-in time servers the clock
synchronised in about eight seconds. Until then the router
marked its replies as unsynchronised.
The next plan caught edited, disabled or deleted records, an added
plain DNS server, disabled certificate checks, a missing root and
a changed time source. It missed added records.

**Checked at `9bfff09`.** All 132 lab checks behaved as designed, 19
of them for names and time. The lab named 14 planted mistakes and
stopped two broken certificate settings. It can’t see plain DNS to
the internet or a disabled time client. In 90 repeats on three guests
there was no false alarm.

Start with a client on each VLAN and confirm both success and
failure cases.

1. Check pool boundaries, gateway, DNS and time settings. A known
   client on a reservations-only VLAN gets its assigned address.
   An unknown client receives no dynamic lease.
2. Disconnect the WAN and stop the identity VM in a test setup.
   Query local records from every VLAN and reach the router from
   Trusted. Confirm a Guest can resolve the same name but cannot
   administer it. Check an uncached public name fails without a
   plaintext fallback. Restore the WAN and verify recovery.
3. Check discovery on 10 and 40, isolation on 30 and direct access
   to the permitted devices. Check a listed domain, an ordinary
   public site and the local router name before, during and after
   pausing the adlist.
4. Renew a test certificate. Check that `www-ssl` presents it
   and that the issuing VM cannot log in to the router.
   Interrupt delivery and try an invalid replacement.
   Verify the last good certificate and local access survive.
5. Boot with no external time, then restore it. Check certificate
   validation, RADIUS, DoH and NTP. Confirm the router never
   advertises an unsynchronised local clock as authoritative.

## Test monitoring and prioritisation

Generate a failed test login, a denied management connection and
an approved configuration change. Find the events in Loki and
confirm interface counters in Prometheus. Stop the collector and
check that local DNS, routing and administration still work.
Check the local buffer and record any gaps after reconnection.

Compare a call or game at idle and under competing uploads and
downloads. Repeat from Work. Measure latency and throughput,
check packet classification and ensure local transfers stay
unshaped. Record the result before proposing any bandwidth cap.

[https]: access.md#protect-the-router
[manifests]: ../../../../../../infrastructure/network/sites/home/vlans/
[code]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/services/dhcp.tf
[devices]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#addresses-for-devices
[lab]: ../../../../../../tools/lab/README.md#check-traffic
[names]: ../../../../../../infrastructure/network/sites/home/names.yaml
[time]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/services/time.tf
[roots]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/services/authorities/
[failure]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#when-public-names-fail
[coverage]: https://developers.cloudflare.com/ssl/edge-certificates/universal-ssl/limitations/#hostname-coverage
[dns-file]: ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/services/dns.tf
[dhcp]: https://manual.mikrotik.com/docs/cli-reference/ip/dhcp-server/
[ntp]: https://manual.mikrotik.com/docs/cli-reference/system/ntp/server/
[tunnel]: https://developers.cloudflare.com/tunnel/get-started/
[cloudflare]: https://developers.cloudflare.com/1.1.1.1/infrastructure/network-operators/
[dns]: https://manual.mikrotik.com/docs/network-management/dns/
[adlist]: https://manual.mikrotik.com/docs/cli-reference/ip/dns/adlist/
[acme]: https://letsencrypt.org/docs/challenge-types/
[fetch]: https://manual.mikrotik.com/docs/cli-reference/tool/fetch/
[certificates]: https://manual.mikrotik.com/docs/authentication-authorization-accounting/certificates/
[syslog]: https://grafana.com/docs/alloy/latest/reference/components/loki/loki.source.syslog/
[snmp-exporter]: https://grafana.com/docs/alloy/latest/reference/components/prometheus/prometheus.exporter.snmp/
[snmp]: https://manual.mikrotik.com/docs/diagnostics-monitoring-and-troubleshooting/snmp/
[queues]: https://manual.mikrotik.com/docs/firewall-and-quality-of-service/queues/queue-tree/
