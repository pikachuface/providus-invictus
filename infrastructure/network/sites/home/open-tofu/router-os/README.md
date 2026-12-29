# MikroTik RB5009UG+S+IN

RouterOS configuration managed with OpenTofu.

<details open>
<summary><strong>Contents</strong></summary>

- [Access point on port 2](#access-point-on-port-2)
- [Firewall rules](#firewall-rules)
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

## Firewall rules

**The [current rules][policy] haven’t been applied to the RB5009.**
Doing so needs separate owner approval.

To allow a connection, add one entry to
[`input.tf`](firewall/input.tf) for traffic **to** the router
or [`forward.tf`](firewall/forward.tf) for traffic **through** it.
For a device rule, copy `home-assistant-to-home-automation`
from the forward list and give it a unique `name`.

- **From.** Set `in_interface` and `src_address` from the same VLAN.
  Name a device as in `var.vlans.servers.devices.vm-home-assistant`,
  or `devices["3d-printer"]` if its name starts with a digit.
  Its [VLAN file](../../vlans/) must give it an `ip_address`.
  The router doesn’t assign that address yet.
- **To.** Set `out_interface` and `dst_address`. The copy still
  points at all of Home Automation. If you omit both, a forwarding
  rule allows **every destination**.
- **Service.** Limit TCP or UDP with `protocol` and `dst_port`.
  For ICMP use `protocol = "icmp"` and `icmp_options`.
- **Format.** Write values as RouterOS stores them, like `"8:0"` for
  ping, ports without spaces and one host without `/32`. Other
  formats only fail during apply.
- **Lab.** Every device a rule names needs a stand-in in
  `LAB_DEVICES` in [sandbox.py][sandbox].

To see your rule before it reaches a router, set up the [offline
checks][mocked] and run this command.

```sh
offline_tofu test -verbose -filter=tests/topology.tftest.hcl
```

Misspelled, empty or unused fields and duplicate names stop it.
Neither these checks nor the [lab][apply] show that the right
connections pass. No committed check sends traffic yet.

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
the root, bridge ports, VLANs and gateway addresses.
The [firewall test](tests/firewall.tftest.hcl) checks the mocked
plan for the final drops, Guests, Work, router administration,
WAN ingress, enabled filter and NAT rules and disabled IPv6.

These checks cannot verify the AP’s settings or live connectivity.
The six `XX:XX:XX:XX:XX:XX` placeholders pass offline validation.
Replace them with verified MAC addresses before creating leases.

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
configured values across **both complete root plans**. Ignore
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

[spare roles]: switching/ports.tf
[sandbox]: ../../../../../../tools/lab/adapters/sandbox.py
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
