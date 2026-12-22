# MikroTik RB5009UG+S+IN

RouterOS configuration managed with OpenTofu.

The access point uses untagged traffic for the personal network.
Set its management VLAN in UniFi to match the
[management manifest](../../vlans/management.yaml).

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

These checks cannot prove live connectivity. Port 2 still accepts
untagged Personal traffic pending the tagged-only AP change.
The six `XX:XX:XX:XX:XX:XX` placeholders pass offline validation.
Replace them with verified MAC addresses before creating leases.

### Review changes to module inputs

The child tests supply their own inputs. A swapped argument in
[`main.tf`](main.tf) can pass those tests. After changing the wiring,
inspect the mocked root plan in the same disposable copy.

```sh
offline_tofu test -verbose -filter=tests/topology.tftest.hcl
```

In the **home** run, check `module.switching` for port 3 PVID 90,
port 4 PVID 99 and port 4 tagged on VLANs 30 and 40 only. Under
`module.routing`, match each `vlan-<name>` to its manifest ID and
check each `vlan_gateway` binds `10.10.<ID>.1/24` to that interface.
