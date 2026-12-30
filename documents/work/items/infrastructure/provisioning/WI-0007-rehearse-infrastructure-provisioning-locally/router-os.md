# RouterOS rehearsal

The [lab][check] rehearses the first OpenTofu apply on disposable
MikroTik Cloud Hosted Router (CHR) guests. No RB5009 was tested.

<details open>
<summary><strong>Contents</strong></summary>

- [First boot only](#first-boot-only)
- [Identify the interfaces](#identify-the-interfaces)
- [Connect the virtual cables](#connect-the-virtual-cables)
- [Prepare the same configuration](#prepare-the-same-configuration)
- [Hand over to OpenTofu](#hand-over-to-opentofu)
  - [Why these choices?](#why-these-choices)
- [Why REST?](#why-rest)
- [Why check traffic this way?](#why-check-traffic-this-way)
  - [Tagged VLAN 99 entering port 4](#tagged-vlan-99-entering-port-4)
  - [Failure and cleanup](#failure-and-cleanup)
- [Where the code lives](#where-the-code-lives)
- [Proposed pull requests](#proposed-pull-requests)

</details>

## First boot only

Boot a [verified CHR image][image] in the existing isolated lab.
Give each boot a new writable copy, even when both cases share
one run directory. The second boot must start from the original
image even if the first guest wrote to its disk.

The worker reads serial output only. Require a live QEMU process
and the exact version and fresh login prompt below, including
both carriage returns and the trailing space.

```python
b"MikroTik 7.24.8 (long-term)\r\r\nCHR Login: "
```

A temporary isolated trial produced those bytes on three starts
at about 3.3 seconds each. Keep the existing 10-second deadline.
See the [work item](README.md#routeros-first-boot) for the
separate implementation check.

At `ready`, kill the launcher relay in one case and request a
stop through the relay in the other. Require [confirmed
disposal][cleanup] in both. The lab sends no RouterOS shutdown
command. If control closes during startup, stop and reap QEMU
without counting disposal as proof of readiness.

Send no input and save no console transcript. First boot
uses no credentials, makes no configuration changes and runs
neither OpenTofu nor traffic checks.

## Identify the interfaces

Run the [console cases][console]. In the results, look for *Prove
login with a fresh console command* and *Match nine roles and the
WAN DHCP client*. These check [first login][chr] and interface
identity independently of the prompt-only tests.

Give each of the [nine hardware roles][hardware] one `e1000`
adapter with a unique, locally administered MAC address generated
for this run. Attach the three verified TAPs to ports 2, 3 and 4.
Give WAN, ports 5–8 and the spare SFP+ stand-in **no network
backend**. The stand-in represents a role only.

1. On a fresh guest, require a read-only command to succeed
   before reporting `authenticated`. Kill the launcher relay
   here and require [confirmed disposal][cleanup].
2. Log in to another fresh guest. [Match each assigned MAC][map]
   to exactly one Ethernet interface. Require its original and
   current MACs to match the assignment and its current name to
   match its factory name. Expect `ether1` through `ether9`,
   each exactly once. Reject extra Ethernet interfaces.
3. Require the sole [initial DHCP client][chr] to use the name
   found for `port_1_wan`. Only then report `identified`,
   request a stop through the relay and confirm disposal.

The [inventory command][inventory] reads only `/interface/ethernet`.
It excludes bridges, VLANs and other non-Ethernet interfaces.
The worker checks the names internally. The report doesn’t list
them. Neither TAP order nor an `ether1` label alone proves which
adapter represents WAN. The check needs no lease, packet exchange
or configuration writes.

## Connect the virtual cables

First boot and the console checks use three [open TAP handles],
one per [network namespace][namespaces] on ports 2, 3 and 4.
During apply, [all five cables][wiring] end inside the sandbox.

An [earlier lab][shim] let guests reach the host through the
same link the host used to reach them.

**Before boot**, compare actual attachments and open handles
with this run’s allowlist. Reject physical links, host IP paths,
NAT, default libvirt networking and any other IPv4 or IPv6 exit.
Check file access separately. Allow only essential files and
devices and restricted result pipes. Keep the serial console
private to the worker in the console cases.
Exclude inherited credentials and unrelated sockets.

Limit privileges to setup. Run provisioning unprivileged.
The [wiring checks][cases] cover an extra TAP and swapped
handles before boot. Never probe live systems.
Namespaces share the workstation kernel. Use trusted code only.
Keep secrets, private data and live networks out.

## Prepare the same configuration

The supervisor copies only [declared][manifest] home site files.
From tracked VLANs the [sandbox] accepts only the ID, subnet,
gateway, dynamic DHCP switch and range. Put `devices` last.
The filter drops whole comment lines and replaces device lists
with made-up [stand-ins][devices]. An unexpected setting stops
the launch.

OpenTofu reads the [router code][root] in a temporary workspace
with the same [relative paths][loader] and resource keys.
The [lab adapter][tofu] supplies synthetic WAN settings and
overrides [RB5009 defaults][hardware] with [CHR names][identity]
and a fresh bridge MAC. Keep [native checks][offline] on their
original inputs.

## Hand over to OpenTofu

OpenTofu takes over the path the console opened.

1. The [worker] logs in and [identifies interfaces][inventory]
   on fresh CHR. It fills in [console.rsc][script] for this run,
   sets temporary credentials, enables `www-ssl`, opens the path
   through Trusted 90 to Management 99 and waits for port 3 to
   forward.
2. OpenTofu starts offline with fresh state, a restricted
   environment, a read-only lockfile and a [local mirror][tools].
   The [provider] trusts the certificate read from the console.
   It uses [REST over HTTPS](#why-rest) at `10.10.99.1:443`
   through `10.10.90.1` on port 3 without DHCP or DNS.
3. [imports.tf][imports] declares [imports][Import] for the
   bridge, port 3 membership, two VLAN interfaces and their
   gateways. The [check][matches] requires unchanged imports
   and additions. OpenTofu doesn’t manage the accounts,
   certificate or HTTPS service.
4. Trusting another certificate for the same address must yield
   just one error, an unknown issuer on the router connection.
5. Apply the saved first plan to the same guest. [Wait][delay]
   until no filter rule is marked `invalid`, then plan again
   with the same state and inputs. Require no changes.
6. [Check traffic][traffic] on that guest before disposal.

### Why these choices?

The coordinator chose this design after the [trial][progress].

- **Certificate.** CHR signs its own certificate for `10.10.99.1`.
  The private key stays on CHR. No workstation CA is needed.
  Each guest has its own certificate, so trusting a different
  one for the same address tests identity without a second guest.
- **Certificate retry.** CHR can [briefly refuse][retry] its
  new certificate. The console tries to assign it to `www-ssl`
  up to five times, one second apart.
- **Clock.** The trial needed no adjustment, so the console
  leaves the clock alone.
- **Console values.** The plan detects differences on import,
  so we don’t generate console commands from OpenTofu.
- **Bridge VLANs.** RouterOS adds entries for VLAN interfaces.
  The console leaves the bridge VLAN table to OpenTofu because
  importing static entries requires internal numbers.
- **WAN.** The console removes the initial DHCP client after
  checking it. OpenTofu creates a [disabled client][wan].

## Why REST?

On 2026-12-25 the owner chose **REST over HTTPS** to bypass
a bug in provider 1.99.1 on the workstation. RouterOS isn’t
the cause and needs no update for this.

The provider’s binary API library can lose an early reply and
wait forever. During apply, the router could create an object
that OpenTofu never records in state. REST skips that library.

We [repeated read-only plans][rest] on disposable CHR.

| Connection | RouterOS | Plans that hung |
| --- | --- | --- |
| Binary API | 7.24.8 | 39 of 1,148 |
| Binary API | 7.25.3 (latest stable at the time) | 4 of 148 |
| REST over HTTPS | 7.24.8 | 0 of 713 |

**Outside the repository**, OpenTofu applied the same code over
REST on both CHR versions. The next plan was empty. OpenTofu
then detected and repaired four manual changes.

**Cost.** `www-ssl` exposes WebFig too, but [WI-0004][access]
already plans to use port 443 for it. [The script][script]
disables API-SSL. Both CHR versions required `api` and `rest-api`
together. The account lacks the [`web` right for WebFig][rights].

**Alternatives**

- **Restart stalled plans.** The lab did this before switching
  to REST. It works for read-only plans. Apply writes, so
  repeating it after a lost reply is unsafe.
- **Wait for a fix.** The [issue][bug] was open. The provider’s
  maintainers had merged nothing since 2026-03-16.
- **Fix the library ourselves.** We’d have to build and maintain
  our own provider.
- **Use a patched provider fork.** [TohaUA 2.11.0][toha] needs
  RouterOS 7.25 or later, ruling it out while the lab uses 7.24.8.
  [forthal 2.17.0][forthal] worked but the fork was a week old
  and changing daily. Either fork would entrust the router
  password to a new maintainer’s code.

Revisit when the provider ships a fixed library or stops
working with the installed RouterOS version.

## Why check traffic this way?

The [traffic check][traffic] usually adds one to four seconds
to the same guest’s run and saves another boot.

- **Separate [table][devices].** Deriving permissions from the
  firewall would compare the rules with themselves. We still
  try ports and addresses in CHR’s rules to catch omissions.
- **[Build packets][packets].** Linux clients would each need
  a network and extra privileges. The worker needs neither and
  sees the receiving port, VLAN tag and source address.
- **Share only port 3.** OpenTofu needs its TAP. QEMU hubs
  on ports 2 and 4 lost packets under load.
- **Send in groups.** Sending everything at once filled the
  queues and lost the same connections every time.
- **Retry.** Ports can take three seconds to start forwarding.
  We need two good passes because CHR keeps only a few packets
  while looking up a device’s MAC address.

### Tagged VLAN 99 entering port 4

On 2026-12-30, CHR 7.24.8 put tagged and untagged Management
frames on port 4 in the same VLAN. The [bridge] keeps accepting
tag 99 unless the owner decides otherwise. On ports 3, 4 and 8,
the check skips tags matching the VLAN for untagged traffic.

### Failure and cleanup

The [supervisor][cleanup] enforces the deadline and handles
launcher loss. The diskless checks cover interruption during
setup and after guest startup. On cancellation the [adapter][tofu]
stops the active OpenTofu process group. The guest must still
stop cleanly. Check the [failure report][failure] for the last
confirmed goal, reason and disposal status.

Stop only this run’s processes. Close their handles and remove
its links, namespaces, guest disks, plans, credentials and
state. Never run `tofu destroy` against the router. Stop and
report uncertain ownership or leftovers. An [earlier run][lock]
needed manual cleanup when QEMU inherited a lock.

## Where the code lives

Keep [native checks][offline] and [first-run files][first-run]
with the router. No separate `tools/provisioning/` is needed.

The [lab] owns isolation, guest lifetime and cleanup. Its
[offline tests][lab-tests] run separately from the [diskless
scenarios][cases], [first boot][boot], [console cases][console]
and [apply case][scenario]. The [test runner][runner] requires
[explicit opt-in][guide] to discover scenarios. Keep CI to
offline checks with synthetic data.

## Proposed pull requests

Steps [1][progress], [2][rest], [3][apply] and [4][results] are
complete. Step 5 still needs [separate approval][next].

1. **Open the path on port 3.** Plan against disposable CHR
   and reject a wrong certificate.
2. **[Switch OpenTofu to REST over HTTPS](#why-rest).** Run the
   same check without restarting stalled plans.
3. **[Apply exactly the saved plan][check]** and require the next
   plan to show no changes. We dropped the console comparison
   because that plan reads every managed object back from CHR.
4. **[Check real traffic](#why-check-traffic-this-way).** Try [allowed
   and denied connections][firewall] to and through CHR.
5. **Finish an interrupted apply.** Stop OpenTofu during writes.
   Resume on the same guest and repeat the checks in step 3.
   Unrelated resources must survive. Report cleanup failures,
   require complete disposal and verify a fresh start.
   [WI-0004][recovery] covers physical recovery.

[open TAP handles]:
  https://www.qemu.org/docs/master/system/invocation.html
[namespaces]:
  https://man7.org/linux/man-pages/man7/network_namespaces.7.html
[shim]:
  https://github.com/pikachuface/homelab/blob/7c4c0b859c005d2ccfa8c981944426b2611107d0/backlog/active/WI-0026-vm-proxmox-debug.md#L19-L22
[root]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/main.tf
[hardware]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/variables.tf
[bridge]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[loader]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/vlans.tf
[offline]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#check-the-home-vlans-offline
[access]:
  ../../network/WI-0004-rebuild-the-home-network/access.md#protect-the-router
[provider]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/providers.tf
[Import]: https://opentofu.org/docs/language/import/
[chr]:
  https://manual.mikrotik.com/docs/getting-started/installation-and-upgrade/install/chr-installation/
[wan]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/routing/addresses.tf
[firewall]: ../../network/WI-0004-rebuild-the-home-network/access.md
[delay]:
  ../../network/WI-0004-rebuild-the-home-network/README.md#firewall-rules-and-nat
[recovery]:
  ../../network/WI-0004-rebuild-the-home-network/recovery.md#prove-the-rebuild
[lock]:
  https://github.com/pikachuface/homelab/blob/7c4c0b859c005d2ccfa8c981944426b2611107d0/backlog/active/WI-0054-install-scenarios.md#L126-L146
[runner]:
  ../../../development/test-runner/WI-0002-run-infrastructure-tests/README.md#scope
[guide]:
  ../../../../../knowledge/guides/development/test-runner.md#choose-what-to-run
[wiring]: ../../../../../../tools/lab/README.md#read-the-evidence
[traffic]: ../../../../../../tools/lab/README.md#check-traffic
[devices]: ../../../../../../tools/lab/models/access.py
[packets]: ../../../../../../tools/lab/models/packets.py
[results]: README.md#check-real-traffic
[next]: README.md#next-decision
[lab]: ../../../../../../tools/lab/README.md
[image]: ../../../../../../tools/lab/README.md#prepare-the-chr-image
[cleanup]: ../../../../../../tools/lab/README.md#trace-cleanup
[lab-tests]: ../../../../../../tests/components/tools/lab/
[cases]: ../../../../../../tests/scenarios/tools/lab/test_isolation.py
[boot]: ../../../../../../tools/lab/README.md#read-the-evidence
[console]: ../../../../../../tools/lab/README.md#check-the-chr-console
[map]: ../../../../../../tools/lab/models/chr_interfaces.py
[inventory]: ../../../../../../tools/lab/adapters/chr_console.py
[identity]: #identify-the-interfaces
[progress]: README.md#open-the-path-on-port-3
[rest]: README.md#switch-opentofu-to-rest-over-https
[apply]: README.md#apply-the-saved-plan-on-chr
[bug]: https://github.com/go-routeros/routeros/issues/33
[rights]: https://manual.mikrotik.com/docs/cli-reference/user/group/
[toha]:
  https://github.com/TohaUA/terraform-provider-routeros/releases/tag/v2.11.0
[forthal]:
  https://github.com/forthal/terraform-provider-routeros/releases/tag/v2.17.0
[retry]: README.md#found-while-testing
[worker]: ../../../../../../tools/lab/adapters/worker.py
[sandbox]: ../../../../../../tools/lab/adapters/sandbox.py
[tofu]: ../../../../../../tools/lab/adapters/open_tofu.py
[matches]: ../../../../../../tools/lab/models/first_plan.py
[check]: ../../../../../../tools/lab/README.md#apply-the-saved-plan
[tools]: ../../../../../../tools/lab/README.md#prepare-opentofu
[failure]: ../../../../../../tools/lab/README.md#read-a-failure-report
[first-run]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/README.md#first-run-on-chr
[script]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/first-run/console.rsc
[imports]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/first-run/imports.tf
[scenario]:
  ../../../../../../tests/scenarios/infrastructure/network/router-os-open-tofu/test_apply.py
[manifest]:
  ../../../../../../tests/scenarios/infrastructure/network/router-os-open-tofu/manifest.json
