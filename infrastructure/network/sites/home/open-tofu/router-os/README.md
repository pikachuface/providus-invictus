# MikroTik RB5009UG+S+IN

RouterOS configuration managed with OpenTofu.

<details open>
<summary><strong>Contents</strong></summary>

- [Access point on port 2](#access-point-on-port-2)
- [Choose the router hardware](#choose-the-router-hardware)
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

## Choose the router hardware

**For the RB5009, omit [`hardware`](variables.tf).** This keeps
the factory port names and fixed bridge MAC. The [spare roles]
(SFP+ and ports 5–7) stay disabled with either mapping.

To override the defaults, supply both fields in one `hardware`
object at the root.

- `factory_names` maps each logical role to a unique factory
  name. Keep exactly the [RB5009 keys](switching/variables.tf).
  For instance, keep `port_1_wan` as the key and replace
  `ether1` with the factory name of the WAN port.
- `bridge_mac` sets the fixed bridge address. Use a nonzero
  unicast MAC with colons.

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
The negative tests reuse [the same rules](validation.tf) through
a symlink in `tests/manifests/`. The topology tests mock RouterOS
and inspect the root, bridge ports, VLANs and gateway addresses.

These checks cannot verify the AP’s settings or live connectivity.
The six `XX:XX:XX:XX:XX:XX` placeholders pass offline validation.
Replace them with verified MAC addresses before creating leases.

### Review changes to module inputs

The child tests supply their own inputs. A swapped argument in
[`main.tf`](main.tf) can pass those tests. After changing the wiring,
inspect the mocked root plan in the same disposable copy.

```sh
offline_tofu test -verbose -filter=tests/topology.tftest.hcl
offline_tofu test -verbose -filter=tests/hardware.tftest.hcl
```

Compare `module.switching` in both root plans. Each port’s
`factory_name` and the bridge’s `admin_mac` should match the
RB5009 defaults in **home** and the [synthetic inputs] in
**alternate_home**. The role names and disabled spares should
stay the same. These mocks cannot verify CHR adapter order or
support on a live router.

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

[spare roles]: switching/ports.tf
[synthetic inputs]: tests/hardware.tftest.hcl
[adoption]: ../../../../../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/recovery.md#recover-the-access-point
