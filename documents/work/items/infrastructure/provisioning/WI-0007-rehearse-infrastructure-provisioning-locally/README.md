---
status: in-progress
---

# Rehearse infrastructure provisioning locally (WI-0007)

Catch provisioning mistakes on the workstation before using the
same configuration and provisioning steps on real hardware.

**All 12 KVM scenarios passed at `e9a77d1` with zero skips.**
A disposable MikroTik Cloud Hosted Router (CHR) [identified all
nine interfaces][identity] without configuration changes. The
lab [stopped and reaped every guest][console]. Console
configuration and the OpenTofu handoff still need approval.

<details open>
<summary><strong>Contents</strong></summary>

- [What we checked](#what-we-checked)
- [Guest disk storage](#guest-disk-storage)
- [RouterOS first boot](#routeros-first-boot)
- [Console login and interface identification][console]
- [Next decision](#next-decision)
- [Beyond RouterOS](#beyond-routeros)

</details>

## What we checked

**Diskless KVM.** On the initial snapshot of [draft PR #47][isolation]
(`b4d338d`), all 50 [offline lab tests] and all 8 [KVM scenarios][vm]
passed with zero skips.

**Isolation.** The scenarios ran inside an extra disconnected
network namespace and a fresh PID namespace. The [lab] rejected
an extra link and swapped TAP handles before boot. An observer
sampled seven QEMU processes. Each had its own loopback-only
network, three TAP handles, KVM access and no effective capabilities.

**Cleanup.** Three tests killed the launcher relay at different
points — with one TAP allocated, after verification but before
boot, and after the guest marker. Each confirmed cleanup
and a fresh boot. The observer found no other processes left in
its PID namespace. Interrupting the runner with Ctrl-C during a
separate stall check also left none. In an offline test,
simulated missing cleanup evidence blocked further launches
in the same test process.

The diskless checks used trusted code and synthetic data. They
didn’t cover CHR, forwarding, the real provider or private restores.

**Hardware inputs.** [PR #45][proposal] recorded the design.
[PR #46][hardware] made the factory port names and bridge MAC
configurable. At `394546e`, the RB5009 plan matched all 38
resource addresses and 113 configured values on `main` at
`aabf034`. Two alternate mappings each changed only nine factory
names and one bridge MAC. Comparing mocked root plans caught
a deliberately omitted argument that the native tests missed.

## Guest disk storage

The owner agreed to keep KVM disks under `/srv`. [PR #56][disks]
merged at `b4493cc`. The [SSD layout][storage] separates reusable
images from disposable guest disks so cleanup can leave the
images intact.

An explicit mount takes extra setup. If it’s missing, the
runner must stop before writing guest disks to the underlying
filesystem. A bind mount can share space with the checkout.
Counting that space twice could let a run fill the disk.

PR #56 covered the runner and synthetic checks only.

## RouterOS first boot

An ordinary user ran the checks from a clean archive of
`500e8c4`. All 17 manifests passed offline verification, as did
all 98 [lab component tests][offline lab tests]. All eight
[diskless cases][vm] and both CHR boots passed with zero skips.

**After review.** From clean archives of `e34c494`, we verified
17 manifests. All 213 component tests (including 103 lab tests),
376 separate runner checks and 10 KVM scenarios passed with
zero skips. The lab stopped and reaped both QEMU processes.
The rerun reproduced the observations below for both CHR boots.

**Isolation.** Both runs used extra user, PID, mount and
disconnected network namespaces. `MAGNUM_OPUS_LAB_SSD` pointed
to a temporary dedicated bind mount under `/tmp` containing the
verified source image. Only the lab could see the mount. No
persistent `/srv` setup was needed.

**First boot.** The first case killed the launcher relay at the
[login prompt][boot]. The second requested a stop through the
relay when a fresh guest reached the same prompt. Neither guest
received input. We didn’t test graceful RouterOS shutdown.

An observer sampled both QEMU processes. Each had its own
loopback-only network namespace, three TAPs, an empty environment
and no effective capabilities. Each used `/dev/null` for input,
a pipe for output, a read-only BIOS and a distinct private
128 MiB disk.

**Cleanup.** No CHR processes, run directories or pending markers
remained after exit. The [source image][image] SHA-256 was
unchanged.

**Separate fault checks on a disposable copy of `e34c494`.**
After the observer saw QEMU open its disk, we killed the relay
before the prompt. The expected error reported `last=verified`,
`reason=launcher lost` and `disposal=confirmed`. A fresh boot
succeeded and cleanup removed both disks.

Replacing the granted directory before handoff prevented writes
to either directory. The runner kept the cleanup marker.

## Console login and interface identification

After [PR #57][first-boot], the owner approved [console
checks][lab-console] on disposable guests. Keep both first boot
tests unchanged so you can still check the prompt without
sending input.

First prove that a read-only command works and cleanup survives
launcher loss. Then match all nine hardware roles by synthetic
MAC address on a fresh guest. Check the initial DHCP client
against the observed WAN interface and request a normal stop.

**Offline.** From a clean archive of `e9a77d1`, we verified
19 manifests. All 279 component tests (including 169 lab tests)
and 378 separate runner checks passed with zero skips. Each
commit after `357c702` passed the same manifest and component
checks on its own.

**KVM.** All 12 scenarios passed with zero skips in 60 seconds.
The run used the same namespaces and temporary bind mount as
[first boot](#routeros-first-boot). Each console guest
used under 19 of its 40 seconds.

- **Login.** CHR joined the two halves of this run’s marker.
  Killing the relay after that confirmed disposal.
- **Identity.** A fresh guest matched all nine roles by MAC
  address. Its sole DHCP client used the interface found for
  `port_1_wan`. A normal stop confirmed disposal.

An observer sampled all four CHR guests. Each had its own
loopback-only network namespace, an empty environment, no
effective capabilities and a distinct private disk. Both console
guests had nine `e1000` adapters with unique addresses from that
run, TAPs on ports 2, 3 and 4 only and a private pipe for serial
input. Both first boot guests still used `/dev/null` for input.

**Cleanup.** No CHR processes, run directories or pending markers
remained after exit. The [source image][image] SHA-256 was
unchanged. The logs contained no console text or MAC addresses.

**Separate checks.** Each ran on its own disposable copy of
`e9a77d1`.

| Change | Result |
| --- | --- |
| Kill the relay 3 s after QEMU starts | `last=verified`, `reason=launcher lost`, `disposal=confirmed`. The next case passed. |
| Press Ctrl+C 3 s after QEMU starts | The active case reached its goal and confirmed disposal. No further guest started. |
| Attach the adapters in another order | Both cases passed. |
| Swap the WAN and port 5 addresses in QEMU | `reason=console failed`, `disposal=confirmed`. |
| Kill QEMU during login | `disposal='unconfirmed'`. The runner kept the guest disk and pending markers and blocked the second case. |
| Remove the image | `FileNotFoundError` and `disposal='not started'`. No guest started. |

Roles follow the MAC address, not the order. The address swap
kept the same nine addresses, so only the WAN check could reject
it. After the QEMU kill, no process still held the disk. We
removed the markers and the disk, and both console cases passed
again.

Ctrl+C doesn’t cancel an active guest. These checks didn’t
cover a DHCP lease, packets, configuration writes or graceful
RouterOS shutdown.

## Next decision

**Console configuration and the [OpenTofu handoff][handoff]
still need approval.** That work includes a temporary certificate
authority, provider target checks, imports and cleanup after
interrupting the provider during apply.

The operator would open a fresh login through port 3 after
closing the console and again after OpenTofu takes over.
This would leave [recovery from factory settings on the
physical router][recovery] untested.

A separate, later PR would check [packet behaviour][packets]
after a second plan shows no changes to managed resources.
Keep hardware settings in HCL unless CHR reveals a reason to
reconsider YAML. Live changes and production tests each need
explicit approval.

The [port 4 policy decision][observation] awaits a tagged
Management 99 observation. [WI-0004][network] still owns
network policy and physical recovery.

## Beyond RouterOS

These are possible follow-up experiments.

1. Replace the server stand-in on port 4 with Proxmox on KVM.
   Use the intended installation process and provision one
   genuine nested VM.
2. Run Talos Linux directly on KVM. Then provision a worker
   through the nested Proxmox host. Change only placement,
   resources and connectivity. Can it join the same control
   plane and run the same workload? Keep the identity VM
   independent of worker placement.
3. Assess isolation and data removal separately before
   considering any local restore from a private backup.
   Keep private data out of CI.

**Access point setup is deferred.** The owner wants to run
Docker images locally for tasks like this and hasn’t decided
whether to use the workstation directly or a dedicated KVM
guest for tools.

[first-boot]: https://github.com/pikachuface/magnum-opus/pull/57
[console]: #console-login-and-interface-identification
[identity]: router-os.md#identify-the-interfaces
[lab-console]:
  ../../../../../../tools/lab/README.md#check-the-chr-console
[boot]: router-os.md#first-boot-only
[image]: ../../../../../../tools/lab/README.md#prepare-the-chr-image
[disks]: https://github.com/pikachuface/magnum-opus/pull/56
[storage]:
../../../../../knowledge/guides/development/test-runner.md#guest-disks
[handoff]: router-os.md#hand-over-to-opentofu
[packets]: router-os.md#acceptance-checks
[recovery]:
  ../../network/WI-0004-rebuild-the-home-network/recovery.md#prove-the-rebuild
[offline lab tests]: ../../../../../../tests/components/tools/lab/
[vm]: ../../../../../../tests/scenarios/tools/lab/test_isolation.py
[lab]: ../../../../../../tools/lab/README.md
[isolation]: https://github.com/pikachuface/magnum-opus/pull/47
[proposal]: https://github.com/pikachuface/magnum-opus/pull/45
[hardware]: https://github.com/pikachuface/magnum-opus/pull/46
[observation]: router-os.md#tagged-vlan-99-entering-port-4
[network]: ../../network/WI-0004-rebuild-the-home-network/README.md
