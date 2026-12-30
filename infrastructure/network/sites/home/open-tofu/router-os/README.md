# MikroTik RB5009UG+S+IN

RouterOS configuration managed with OpenTofu.

<details open>
<summary><strong>Contents</strong></summary>

- [Access point on port 2](#access-point-on-port-2)
- [Addresses for devices](#addresses-for-devices)
- [Names for devices](#names-for-devices)
- [When public names fail](#when-public-names-fail)
- [Firewall rules](#firewall-rules)
- [Access by MAC address](#access-by-mac-address)
- [Choose the router hardware](#choose-the-router-hardware)
- [Why REST?](#why-rest)
- [First run on CHR](#first-run-on-chr)
- [Check the home VLANs offline](#check-the-home-vlans-offline)
  - [Review module inputs](#review-changes-to-module-inputs)

</details>

## Access point on port 2

The [bridge](switching/bridge.tf) expects **tagged traffic only**
from the UniFi access point (AP) in normal operation.

Before rollout, compare the AP’s actual UniFi settings with the
[tagged VLANs](switching/vlans.tf). Live checks and rollout each
require explicit owner approval.

- **Wi-Fi** — The AP must tag traffic for Personal 10, Guests 20,
  Home Automation 30 and Work 50.
- **AP management** — The AP must tag its own traffic on
  [Management 99](../../vlans/management.yaml).

If the AP sends Personal traffic untagged, **Personal Wi-Fi
clients will lose network access**. Untagged management traffic
would also leave the AP unreachable over this link. Resolve any
mismatch before rollout.

Temporary untagged access for [factory adoption][adoption] is
a separate proposal. The normal configuration has no such mode.

## Addresses for devices

**Unlisted devices** get an address from `dhcp_range` on Personal,
Guests, Home Automation and Work. Servers, Trusted and Management
answer only devices with a [DHCP reservation](services/dhcp.tf).

- **Fixed address.** Add a device to the [VLAN file](../../vlans/)
  under `devices` with `address_assignment: dhcp`, `mac_address` and
  a free `ip_address` outside the range. Then apply. A device that
  already has a dynamic address moves at its next renewal (within
  15 minutes on CHR 7.24.8).
- **Unique names per VLAN.** If you copy a device without renaming
  it, OpenTofu stops and reports the duplicate name and VLAN file.
- **MAC not known yet.** Enter `XX:XX:XX:XX:XX:XX`. OpenTofu names
  the device and stops the whole plan, as it does for the 3D printer.
- **Swap addresses.** RouterOS rejects duplicates, so apply three
  times. Move the first device to a free address outside the range.
  Move the second to the first’s old address. Move the first to
  the second’s old address.

## Names for devices

Add a [home name][dns] under `names` in [names.yaml](../../names.yaml)
like `octo-print: home-automation/3d-printer`. Use `VLAN/gateway` for
the router. Write names in lowercase without quotes, indented by two
spaces. A duplicate or an unknown [VLAN/device](../../vlans/) then
stops the plan. Check the spelling. Then apply.

## When public names fail

Check the internet connection and router clock. If the router logs
`no trusted CA certificate found`, these steps work without DNS.

1. On the workstation, find the root name after `CN=` in the first
   line. Continue only if the last line says `Verification: OK`.
   ```sh
   openssl s_client -connect 1.1.1.1:443 -verify_ip 1.1.1.1 \
     </dev/null 2>&1 | grep -E '^(depth|Verification)'
   ```
2. Copy the matching trusted root from `/etc/ssl/certs/` to
   [services/authorities/](services/authorities/). Keep underscores
   for spaces and change `.pem` to `.crt`.
3. Apply. OpenTofu connects by IP. Add the file to the [scenario
   manifest][scenario] before committing or the offline check fails.

## Firewall rules

**The [current rules][policy] haven’t been applied to the RB5009.**
Doing so needs separate owner approval.

To allow an IP connection, add a rule with a unique `name` in
[`input.tf`](firewall/input.tf) for traffic **to** the router or
[`forward.tf`](firewall/forward.tf) for traffic **through** it.

- **From.** Match `in_interface` and `src_address` to one VLAN.
- **To.** Set `out_interface` and `dst_address` for forwarding.
  Omitting both allows **every destination**.
- **Device.** Use `var.vlans.servers.devices.vm-home-assistant`
  or `devices["3d-printer"]` for a leading digit. The [VLAN
  file](../../vlans/) supplies `ip_address`.
- **Service.** Set `protocol` and `dst_port` for TCP or UDP.
  For ping use `protocol = "icmp"` and `icmp_options = "8:0"`.
  Omit spaces between ports and `/32` on hosts. Other formats
  can fail during apply.

In [access.py][access], add the connection to `ALLOWED`. To let
Personal reach Home Assistant on TCP 8123, add
`"vm-home-assistant": ["tcp 8123"]` under `personal`. Use device
or VLAN names, or `every VLAN` as the source. Targets also include
`internet`, `own gateway` and `router` (`10.10.99.1` only).
When a rule first names a device, give it a [free last number][access]
under its VLAN in `DEVICES`, like `"vm-home-assistant": 254`.

[Check the rule offline][mocked] for misspelled, empty or
unused fields and duplicate names.

```sh
offline_tofu test -verbose -filter=tests/topology.tftest.hcl
```

[Prepare the lab][run], then run the [traffic check][traffic]
from the repository root. The default run skips it.

```sh
./bin/run-tests --scenarios \
  tests/scenarios/infrastructure/network/router-os-open-tofu
```

For the Home Assistant example, expect `blocked` without the rule
and `open` without its `ALLOWED` entry. If you omit `dst_port`,
the offline check passes but the lab reports other TCP ports open.
A device missing from `DEVICES` stops the lab before boot if
`ALLOWED` names it. Otherwise expect `plan failed`.

On the router, `/ip/firewall/filter/print` shows each rule with its
chain and entry name as the comment, for example
`forward-guests-to-internet`. OpenTofu detects when someone moves,
removes or disables a managed rule. It misses rules added by hand.

**Rename `administration-from-trusted` only with a
[`moved` block][moved]** so OpenTofu updates it in place.
Otherwise it deletes the rule and creates its replacement below
the final drop. An interruption before reordering locked everyone
out on CHR.

Rules took about a second to take effect on CHR, so wait a few
seconds after apply before [testing a fresh login][recovery].

**Rule changes affect only new connections.** The [first rule in
each chain](firewall/filter.tf) accepts established and related
traffic. On 2026-12-30 we removed a rule on CHR 7.24.8. A ping
and a UDP exchange continued until CHR forgot the connections.

## Access by MAC address

MAC access bypasses the IP firewall. Edit services in
[`mac-access.tf`](system/mac-access.tf). MAC Telnet, MAC ping,
CDP and LLDP are off. Only Trusted has MAC WinBox and gets MNDP
announcements. One list controls both.

To change the VLAN (Trusted), set `trusted_interface` in
[`main.tf`](main.tf) and `MAC_WINBOX_VLAN` in [access.py][access].
**Deleting the module blocks MAC WinBox for everyone.**

## Choose the router hardware

**For the RB5009, omit [`hardware`](variables.tf).** This keeps
the factory port names and fixed bridge MAC. The [spare roles]
(SFP+ and ports 5–7) stay disabled with either mapping.

To override the defaults, supply both fields in one `hardware`
object at the root.

- `factory_names` maps each logical role to a factory name.
  Names must be unique and nonempty, with no leading or
  trailing whitespace. Before using the mapping, verify each
  factory name against the intended adapter on the router.
  Keep exactly the [RB5009 keys](switching/variables.tf).
  For instance, keep `port_1_wan` as the key and replace
  `ether1` with the factory name of the WAN port.
- `bridge_mac` sets the fixed bridge address. Use a nonzero
  unicast MAC with colons.

## Why REST?

The [provider](providers.tf) on the workstation uses **REST
over HTTPS** because its binary API (`apis://`) library can
lose a reply and wait forever. During apply, the router could
create an object that OpenTofu never records in state.
RouterOS isn’t the cause and needs no update for this.
See [CHR results and alternatives][decision].

## First run on CHR

**The lab uses CHR 7.24.8. No RB5009 was tested.** Real
hardware requires separate owner approval.

[console.rsc](first-run/console.rsc) requires a fresh router
without default configuration. It sets the admin password,
disables unencrypted services, both binary API services and
the reverse proxy, removes all DHCP clients and bridges port 3
with two VLANs. It also enables `www-ssl` on port 443 with a
one-day certificate, exposing WebFig as well as REST. It creates
the `opentofu` account without the [`web` right][rights].

The [lab][apply] adds [imports.tf][imports] to its temporary root.
On disposable CHR, OpenTofu applies the saved plan to adopt six
objects from the console and [create the rest](main.tf).
The next plan must show no changes.

Keep imports in [first-run/](first-run/).
In the root module they break [mocked tests][mocked] with
`Importing is not supported in testing context`.

## Check the home VLANs offline

Use a disposable copy of the tracked home directory on Linux.
Preserve symlinks and the lockfile. Start here with OpenTofu
1.13.11 on your PATH and set `mirror` to the absolute path of a
local provider mirror containing RouterOS 1.99.1. Leave credentials,
variable files and state out of the copy.

```sh
tofu_bin=$(command -v tofu)
scratch_home=$(mktemp -d)

offline_tofu() {
  env -i HOME="$scratch_home" PATH=/usr/bin:/bin \
    CHECKPOINT_DISABLE=1 unshare --user --map-root-user --net \
    "$tofu_bin" "$@"
}

offline_tofu init -backend=false -input=false \
  -lockfile=readonly -plugin-dir="${mirror:?Set mirror first}"
offline_tofu fmt -check -recursive
offline_tofu validate
offline_tofu test
```

`validate` checks the [real manifests](../../vlans/).
The [manifest tests](tests/manifests.tftest.hcl) reuse
[the same rules](validation.tf) through a symlink in
`tests/manifests/`. The
[hardware rejection cases](tests/hardware.tftest.hcl) call
`./switching` directly and expect
[input validation](switching/variables.tf#L22-L62) to reject
`var.hardware`. The topology tests mock RouterOS and inspect
the root, bridge ports, VLANs, gateway addresses and MAC access.
The [firewall test](tests/firewall.tftest.hcl) checks the mocked
plan for the final drops, Guests, Work, router administration,
WAN ingress, enabled filter and NAT rules and disabled IPv6.

These checks cannot verify the AP’s settings or live connectivity.
Both mocked root plans skip `module.services`. Only the [lab][apply]
checks how [`main.tf`](main.tf) wires it. The separate
[`services` run](tests/topology.tftest.hcl) uses sample inputs.

### Review changes to module inputs

The child tests supply their own inputs. If [`main.tf`](main.tf)
stops passing `hardware` to the switching module, the tests can
still pass while both root plans use the RB5009 defaults.
Review both mocked root plans by hand in the same disposable copy.

```sh
offline_tofu test -verbose -filter=tests/topology.tftest.hcl
offline_tofu test -verbose -filter=tests/hardware.tftest.hcl
```

Check **home** against the [RB5009 defaults](switching/variables.tf)
and **alternate_home** against the [synthetic inputs]. Compare
configured values across **both root plans**. Ignore
placeholders generated by the mock provider.

- Resource addresses must be identical.
- With these inputs, exactly ten values should differ in
  `module.switching` — nine port `factory_name` values and the
  bridge’s `admin_mac`.
- Everything else must match, including role names, disabled
  spares, routing and VLAN policy.

These mocks cannot verify CHR adapter order or support on a
live router.

In the **home** run, check `module.switching`.

- Find `port_2_access_point` in the bridge ports. Expect
  `frame_types = "admit-only-vlan-tagged"`, `ingress_filtering = true`
  and **no configured PVID**. Any explicit value, including 10
  or 99, fails this check. RouterOS may report a default at
  runtime. Check the bridge has `vlan_filtering = true`.
- In the bridge VLAN entries, look for `port_2_access_point` in
  `tagged` on **10, 20, 30, 50 and 99 only**. It must be absent
  from 40 and 90 and from every `untagged` list.
- Check port 3 PVID 90, port 4 PVID 99 and port 4 tagged on
  VLANs 30 and 40 only.

Under `module.routing`, match each `vlan-<name>` to its manifest
ID and check each `vlan_gateway` binds `10.10.<ID>.1/24` to
that interface.

In `module.firewall`, check that NAT and internet rules use
`port_1_wan` and each rule pairs interfaces and subnets from
the same VLAN.

In `module.system`, check that only `vlan-trusted` is on the list.

[spare roles]: switching/ports.tf
[access]: ../../../../../../tools/lab/models/access.py
[run]: ../../../../../../tools/lab/README.md#choose-a-check
[traffic]: ../../../../../../tools/lab/README.md#check-traffic
[scenario]: ../../../../../../tests/scenarios/infrastructure/network/router-os-open-tofu/manifest.json
[dns]: ../../../../../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/services.md#resolve-private-and-public-names
[policy]:
  ../../../../../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/access.md
[moved]: https://opentofu.org/docs/language/modules/develop/refactoring/
[recovery]:
  ../../../../../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/recovery.md#protect-administrative-access
[rights]: https://manual.mikrotik.com/docs/cli-reference/user/group/
[decision]:
  ../../../../../../documents/work/items/infrastructure/provisioning/WI-0007-rehearse-infrastructure-provisioning-locally/router-os.md#why-rest
[imports]: first-run/imports.tf
[mocked]: #check-the-home-vlans-offline
[apply]: ../../../../../../tools/lab/README.md#apply-the-saved-plan
[synthetic inputs]: tests/hardware.tftest.hcl
[adoption]: ../../../../../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/recovery.md#recover-the-access-point
