---
status: in-progress
---

# Rehearse infrastructure provisioning locally (WI-0007)

Catch provisioning mistakes on the workstation before using the
same configuration and provisioning steps on real hardware.

OpenTofu now [applies the saved plan][apply] on a disposable
MikroTik Cloud Hosted Router (CHR) and checks that the next
plan proposes no changes. It connects over [REST][rest] because
the provider can [wait forever][decision] over the binary API.
The lab [checks traffic][traffic] on that guest against a table
from the [network plan][policy]. This excludes interrupted applies,
reboots and the RB5009.

<details open>
<summary><strong>Contents</strong></summary>

- [What we checked](#what-we-checked)
- [Guest disk storage](#guest-disk-storage)
- [RouterOS first boot](#routeros-first-boot)
- [Console login and interface identification][console]
- [Open the path on port 3][plan]
  - [Found while testing](#found-while-testing)
  - [Separate failure checks](#separate-failure-checks)
- [Switch OpenTofu to REST over HTTPS][rest]
- [Apply the saved plan on CHR][apply]
- [Check real traffic](#check-real-traffic)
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

These checks build on [PR #57][first-boot] at `357c702`.
The owner agreed to console login and interface identification
as the next step. We kept the [checks][lab-console] read-only
and used disposable guests. Both first boot tests still check
the prompt without sending input.

**Offline.** From a clean archive of `e9a77d1`, we verified
19 manifests. All 279 component tests (including 169 lab tests)
and 378 separate runner checks passed with zero skips. Each
commit after `357c702` passed the same manifest and component
checks on its own.

**KVM.** All 12 scenarios passed with zero skips in 60 seconds.
The run used the same namespaces and temporary bind mount as
[first boot](#routeros-first-boot). The console steps took 25.6
and 18.5 seconds. The first included about 7 seconds waiting for
first boot. Each console guest used under 19 of its 40 seconds.

- **Login.** CHR joined the two halves of this run’s marker.
  Killing the relay after that confirmed disposal.
- **[Identity][identity].** A fresh guest matched all nine roles
  by MAC address. Its sole DHCP client used the interface found for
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
| Kill QEMU during login | `disposal='unconfirmed'`. One disk and two [markers][pending] remained. The second case never started. |
| Remove the image | `FileNotFoundError` and `disposal='not started'`. No guest started. |

Roles follow the MAC address, not the order. The address swap
kept the same nine addresses, so only the WAN check could reject
it.

After the QEMU kill, no process still held the disk. We removed
the disk and both markers. Both console cases then passed again.

These checks didn’t cover a DHCP lease, packets, configuration
writes or graceful RouterOS shutdown.

## Open the path on port 3

On 2026-12-24 the owner approved a throwaway trial. The
coordinator then proposed a first PR to [plan over port 3][handoff]
on disposable CHR guests only. The owner asked the coordinator
to implement it with Codex.

**Trial outside the repository.** Before the certificate retry,
two fresh guests used the commands and imports of the time over
API-SSL. The [version at `0c04510`][first-run] includes the retry.
Apply succeeded and the next plan showed no changes.

**Offline.** Clean copies of `0c04510` passed 20 manifests,
305 component tests (195 lab), 378 runner self-tests and
[37 OpenTofu tests][offline] without skips. Each code commit
after `9c0250a` passed manifests and components independently.

**KVM.** With [first boot’s isolation](#routeros-first-boot),
all 13 scenarios took 82.5 seconds. The new case
alone took 23.5 of 40 seconds.

The [check][matches] records no plan counts. A separate
disposable copy requiring exactly 6 unchanged imports and
32 additions passed. Requiring 33 additions failed.

**Isolation.** An observer saw OpenTofu and the provider
sharing QEMU’s port 3 namespace without capabilities. No
[device list][inputs] entered the sandbox. [worker.py][worker]
names the workstation and its reserved address. Router code
retains port names and the RB5009’s fixed bridge MAC.

### Found while testing

**39 of 1,148 plans over API-SSL hung** on disposable CHR under
load, about 1 in 70 alongside one busy suite and 1 in 20 alongside
several. In provider 1.99.1 the [API library][lost] could lose
a reply arriving before it registered the request. Over REST,
the same plan and imports ran 287 times under that load without
hanging. At `0c04510` the lab restarted plans after five seconds.
All 138 repeated checks passed under load although 7 plans hung.

**Intermittent `console failed`.** CHR temporarily refused 12 of
815 fresh certificates for up to 0.12 seconds after signing.
With retries, all 346 succeeded, five on attempt two. Across
1,636 repeats of account, port, bridge, VLAN and address commands,
no other intermittent failure appeared.

### Separate failure checks

Each check used a disposable copy of `0c04510`. All cases in
the table confirmed disposal. One-off interruptions came
0.1 seconds into the first plan.

| Change | Result |
| --- | --- |
| Port 3 admits all frames | `reason=plan differs` |
| Port 3 PVID 91 | `reason=deadline`. Path closed. |
| Misspelled command | `reason=console failed` |
| Missing VLAN ID | `reason=deadline`. CHR waited for input. |
| Wrong import name, API password or one altered ZIP bit | `reason=plan failed` |
| Kill `tofu` | `reason=plan failed` |
| Suspend `tofu` | Restarted. The case passed. |
| Cut off every plan | `reason=deadline` |
| Give the second plan CHR’s own certificate | `reason=wrong certificate accepted` |
| Kill relay | `reason=launcher lost` |
| Ctrl+C without a hang | Case reached `planned`. Run interrupted. No further guest started. |

- **Missing `open-tofu/` or non-executable `tofu`.**
  `disposal='not started'`. No guest launched.
- **Undeclared inputs.** The router and VLAN directories held
  extra files, including state, plans, variables, secrets and
  a link outside the repository. None reached the sandbox.
  The case passed.
- **Kill QEMU.** At deadline, `disposal='unconfirmed'`.
  One disk and one [marker][pending] remained.

## Switch OpenTofu to REST over HTTPS

On 2026-12-25 the owner [chose REST][decision] because the
provider on the workstation can lose a reply over the binary API
and wait forever.

**Trial outside the repository.** That day, six or seven CHR
guests ran side by side. Those counted here repeated the first
plan for 40 seconds. On 7.25.3 the binary API hung in 4 of 148
plans. On 7.24.8 REST completed 95 more plans without hanging. With
the [earlier 287](#found-while-testing) and 331 full plans from
the repeated check below, that’s **713 REST plans without a hang**.

We ran the following checks on clean or disposable copies of
the code at `11ca158` with the [same isolation](#routeros-first-boot).

**Offline.** All 20 manifests, 303 component tests (193 lab),
378 runner self-tests and [37 OpenTofu tests][offline] passed
without skips. Each code commit since `6fea64b` also passed
manifest and component checks independently.

**KVM.** All 13 scenarios passed in 88 seconds without skips.
The plan still showed exactly 6 unchanged imports and 32 additions.

**Repeated check.** Four guests ran side by side. All 331
checks finished without a hang or restart. Each ran
one full plan and a second plan that rejected the wrong
certificate. Only the full plans count towards 713.

**Separate failure checks.** Each case below used its own
disposable copy and confirmed disposal.

| Change | Result |
| --- | --- |
| Restore `apis://…:8729` in `providers.tf` | `reason=plan failed` |
| Use `http://` in `providers.tf` | `reason=plan failed` |
| Remove `api` or `rest-api` | `reason=plan failed` in both cases |
| Configure `www-ssl` but leave it disabled | `reason=plan failed` |
| Suspend `tofu` | `reason=deadline`. No restart. |

All other [earlier checks](#separate-failure-checks) behaved as
before. *Cut off every plan* only tested the restart, so we
dropped it.

## Apply the saved plan on CHR

On 2026-12-29 the owner approved [apply][handoff] on disposable
CHR only. The owner asked whether the lab was overbuilt, then
kept it to catch problems before deployment. The worry was that
upgrades force test rewrites.

**Maintenance.** At `e7207c1`, a RouterOS version change broke
21 of 193 offline lab tests and a provider change broke 2.
Renaming an unused port role broke 7. All three changes now pass.
Tests read the [versions][updates] from the code. Each new router
or VLAN file needs one line in the [scenario manifest][manifest].
A lab test names missing files. Moving Trusted or Management also
means editing the lab and a few tests that repeat their addresses.

**Results at `c1f9a5a`.** We used clean or disposable copies with
the [same isolation](#routeros-first-boot). Nothing was skipped.
Offline, 20 manifests, 305 component tests (195 lab), 378 runner
self-tests and [37 OpenTofu tests][offline] passed. All 13 scenarios
passed in 98 seconds. The first plan still showed exactly
6 unchanged imports and 32 additions.

The [apply check][check] took 29 seconds alone and up to 32
with four guests side by side. That left too little of the
40-second limit. We raised it to 60 seconds and the runner’s
Ctrl+C wait for active disk cases from 60 to 80 seconds.

**Failure checks.** Each used its own disposable copy and confirmed
disposal. The [earlier checks][rest] behaved as before.

| Change | Result |
| --- | --- |
| Duplicate WAN address | First plan passed. `reason=apply failed` |
| Tag Trusted on port 3 | `reason=deadline`. OpenTofu cut its link. |
| Account without `write` | `reason=apply failed` |
| Skip apply | `reason=changes remain` |
| Kill `tofu` during apply | `reason=apply failed` |
| Suspend `tofu` during apply | `reason=deadline` |
| Kill the relay during apply | `reason=launcher lost` |
| Ctrl+C during apply | Run interrupted. Nothing left behind. |

A wrong change passed too: enabling the WAN DHCP client.

## Check real traffic

On 2026-12-29 the owner chose a separate PR for the traffic check.
Of ten mistakes on disposable CHR 7.24.8, offline tests caught
four and the lab caught one of those. Only traffic exposed the
other six, including Personal reaching every VLAN and misplaced NAT.

On 2026-12-30 the owner approved the [traffic check][design].
CHR 7.24.8 accepted 18 switching and firewall mistakes, including
Home Automation missing on port 4. Offline tests caught 9, the
previous lab none and the prototype all 18.

**Results at `d0d25fb`.** We used clean or disposable copies
and skipped nothing. Offline, 20 manifests, 319 component tests
(209 lab), 378 runner self-tests and 38 OpenTofu tests passed.
All 13 scenarios passed in 97 seconds. The apply case tried
1,669 connections (207 allowed) in about a second.

We repeated each of the 18 mistakes on a fresh guest, plus 15 more
from the reviews, such as a missing default route, a rule without
its port and a port forward. The lab named the affected connections
every time. It also caught an open port missing from the table and
a misspelled name in the table. The check passed when we opened
a port and added its entry. We repeated the check 86 times
on three guests without a false alarm.

## Next decision

Next, review the [WI-0004 system policy proposal][system] for
WinBox and Telnet by MAC address and neighbour discovery.

[Interrupted apply recovery][proposals] still needs separate
owner approval. We stopped OpenTofu at seven points during
initial rule creation on CHR.
Login remained available every time. We didn’t try to finish
those applies.

Keep hardware settings in HCL unless CHR reveals a reason to
reconsider YAML. Live changes and production tests each need
explicit approval.

[WI-0004][network] still owns network policy and
[physical recovery][recovery].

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

[first-boot]: https://github.com/pikachuface/magnum-opus-archive/pull/57
[console]: #console-login-and-interface-identification
[identity]: router-os.md#identify-the-interfaces
[lost]: https://github.com/go-routeros/routeros/issues/33
[inputs]: router-os.md#prepare-the-same-configuration
[worker]: ../../../../../../tools/lab/adapters/worker.py
[plan]: #open-the-path-on-port-3
[rest]: #switch-opentofu-to-rest-over-https
[apply]: #apply-the-saved-plan-on-chr
[updates]:
  ../../../../../../tools/lab/README.md#upgrade-routeros-or-the-provider
[manifest]:
  ../../../../../../tests/scenarios/infrastructure/network/router-os-open-tofu/manifest.json
[decision]: router-os.md#why-rest
[check]: ../../../../../../tools/lab/README.md#apply-the-saved-plan
[matches]: ../../../../../../tools/lab/models/first_plan.py
[first-run]:
  https://github.com/pikachuface/magnum-opus-archive/tree/0c045107492e8f3c4f1ebce1c638ec4482a0ce69/infrastructure/network/sites/home/open-tofu/router-os/first-run
[offline]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
[proposals]: router-os.md#proposed-pull-requests
[lab-console]:
  ../../../../../../tools/lab/README.md#check-the-chr-console
[boot]: router-os.md#first-boot-only
[image]: ../../../../../../tools/lab/README.md#prepare-the-chr-image
[disks]: https://github.com/pikachuface/magnum-opus-archive/pull/56
[storage]:
../../../../../knowledge/guides/development/test-runner.md#guest-disks
[pending]:
  ../../../../../knowledge/guides/development/test-runner.md#check-a-pending-launch
[handoff]: router-os.md#hand-over-to-opentofu
[recovery]:
  ../../network/WI-0004-rebuild-the-home-network/recovery.md#prove-the-rebuild
[offline lab tests]: ../../../../../../tests/components/tools/lab/
[vm]: ../../../../../../tests/scenarios/tools/lab/test_isolation.py
[lab]: ../../../../../../tools/lab/README.md
[isolation]: https://github.com/pikachuface/magnum-opus-archive/pull/47
[proposal]: https://github.com/pikachuface/magnum-opus-archive/pull/45
[hardware]: https://github.com/pikachuface/magnum-opus-archive/pull/46
[design]: router-os.md#why-check-traffic-this-way
[traffic]: ../../../../../../tools/lab/README.md#check-traffic
[system]:
  ../../network/WI-0004-rebuild-the-home-network/access.md#protect-the-router
[network]: ../../network/WI-0004-rebuild-the-home-network/README.md
[policy]: ../../network/WI-0004-rebuild-the-home-network/access.md
