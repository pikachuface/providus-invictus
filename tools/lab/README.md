# Check local KVM isolation and cleanup

Check virtual cables and cleanup with a diskless VM, or boot
MikroTik Cloud Hosted Router (CHR) to check login, identify
interfaces or apply the home configuration and check traffic.

**Use trusted code only.** The sandbox shares the workstation
kernel. OpenTofu reads tracked router code and VLAN settings
without your device lists. Keep secrets, private data and live
networks out.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose a check](#choose-a-check)
- [Prepare the CHR image](#prepare-the-chr-image)
  - [Verify the download](#verify-the-download)
  - [Copy to the dedicated SSD](#copy-to-the-dedicated-ssd)
- [Prepare OpenTofu](#prepare-opentofu)
- [Read the evidence](#read-the-evidence)
  - [Check the CHR console](#check-the-chr-console)
  - [Apply the saved plan](#apply-the-saved-plan)
  - [Check traffic](#check-traffic)
  - [Read a failure report](#read-a-failure-report)
- [Trace cleanup](#trace-cleanup)
- [Upgrade RouterOS or the provider][upgrade]
- [After a workstation update](#after-a-workstation-update)

</details>

## Choose a check

Run these checks from the repository root as an ordinary user.
The default `./bin/run-tests` runs offline component tests only.
These runs share the [cached report][report] at
`.cache/test-runner/overview.md`. To review an earlier guest
run after an offline check, open its [saved report][history].
A [lock conflict][locks] stops the new run before it replaces
the cached report.

- **Offline lab only** — `./bin/run-tests tests/components/tools/lab`
  checks the [access table][access] and runs the other [component
  tests][offline] with substitutes for the sandbox and guest.
- **Diskless KVM only** — run the [isolation checks][cases] with
  `./bin/run-tests --scenarios tests/scenarios/tools/lab`.
  You need neither an SSD mount nor a disk image.
- **CHR first boot only** — [prepare the image][prepare] once.
  Both cases stop at the login prompt without sending input.

  ```sh
  ./bin/run-tests --scenarios \
    tests/scenarios/infrastructure/network/router-os
  ```

- **CHR console only** — use the same prepared image for both
  [console checks](#check-the-chr-console).

  ```sh
  ./bin/run-tests --scenarios \
    tests/scenarios/infrastructure/network/router-os-console
  ```

- **Apply and check traffic on CHR** — prepare the [image][prepare]
  and [both OpenTofu files][tools] on the dedicated SSD.

  ```sh
  ./bin/run-tests --scenarios \
    tests/scenarios/infrastructure/network/router-os-open-tofu
  ```

- **All 13 scenarios** — `./bin/run-tests --scenarios` includes
  the [apply check](#apply-the-saved-plan) and needs the same files.

Keep component and scenario paths in [separate commands][scope].
Without the flag, a scenario directory alone gives `ZERO TESTS`
and exits `1`.

Check the [resource limits][resources] before starting.
The [scheduler] budgets each file separately. Cases within a file
run in sequence. Only one worker can use the lab at a time.

- The eight [diskless cases][manifest] each request 512 MiB
  of RAM and 8 MiB of scratch space.
- The [first boot][chr-manifest] and [console][console-suite]
  files each request 768 MiB of RAM for a 512 MiB guest,
  8 MiB of scratch space and 256 MiB for guest disks.
- The [apply case][apply-suite] needs 1,024 MiB RAM, 8 MiB scratch
  space and a 128 MiB guest disk.

For first boot or the console pair on a separate filesystem,
leave **at least 384 MiB free** after preparing the files.
Allow extra space for filesystem overhead. The first 128 MiB disk
remains while the runner checks for the full 256 MiB free
before the second boot. If the filesystem also holds scratch
files or reports, [include their space too][resources].

The [supervisor] allows **10 seconds per diskless or first boot
launch** and **60 seconds per console or OpenTofu case**, including
boot. Each diskless relay kill case gets a fresh limit for its
second boot.

The KVM checks expect this workstation’s x86-64 Linux setup.

- Permission to create user, PID, mount and network namespaces
  with Bubblewrap as an ordinary user.
- Read and write access to `/dev/kvm` and `/dev/net/tun`.
- `bwrap`, `python3` (3.13), `ip` and `qemu-system-x86_64` in
  `/usr/bin/` with the [listed runtime files][runtime] under
  `/usr/lib64/`.
- **All CHR checks** need `bwrap` with `--bind-fd` and
  `/usr/share/qemu/bios-256k.bin`.
- **OpenTofu** also needs `--ro-bind-fd` and `--ro-bind-data`.

Tests download nothing. OpenTofu installs the provider from the
local ZIP inside the sandbox. Missing prerequisites? Use the
offline check.

## Prepare the CHR image

Do this once as your ordinary user. Stop on any unexpected
error or checksum mismatch. Never use the playground or its files.

### Verify the download

Save MikroTik’s [7.24.8 long-term x86 RAW ZIP][zip] in
`~/Downloads/`. Check the 45,304,017-byte archive against
the **ZIP SHA-256 published by [MikroTik][vendor]**.

```sh
cd ~/Downloads
sha256sum chr-7.24.8.img.zip
```

```text
8e3592e2eeed76ae3133aa1105bf087c55527f65b464b00f739652c443f04752
```

Extract the single member into a **new, empty directory**.
If the directory already exists, stop. The **raw SHA-256**
below was measured locally on the 134,217,728-byte image from
the verified ZIP.

```sh
mkdir -m 700 chr-7.24.8 && unzip -n chr-7.24.8.img.zip -d chr-7.24.8
sha256sum chr-7.24.8/chr-7.24.8.img
```

```text
8ecc9b23309e1f8c2324b49912bdb0f45911322a778da4b589abda4291b37633
```

### Copy to the dedicated SSD

Enter the existing dedicated lab mount. If you set
`MAGNUM_OPUS_LAB_SSD`, use that absolute path below instead
and save it for [recovery][pending].

```sh
cd /srv/magnum-opus/storage/ssd
findmnt --mountpoint "$PWD" --submounts --output TARGET,SOURCE
namei -l "$PWD/images/router-os/chr-7.24.8.img"
```

**Stop unless** `findmnt` shows exactly the intended mount and
source, with no nested mounts. Check every component in `namei`.
Expect `No such file or directory` for the first missing part
below the mount. Stop at any symlink or existing image.

Stay in the checked mount. Make the verified regular file
read-only and copy it without replacing anything.

```sh
chmod 400 ~/Downloads/chr-7.24.8/chr-7.24.8.img
mkdir -p images/router-os
cp --update=none-fail ~/Downloads/chr-7.24.8/chr-7.24.8.img \
  images/router-os/
ls -l images/router-os/chr-7.24.8.img
```

Expect a regular file with mode `-r--------` and link count
`1`. Return to the repository root to [run CHR](#choose-a-check).
The [runner][mount] checks the mount again. The [lab][adapter]
checks the image and verifies each fresh copy before boot.

## Prepare OpenTofu

Allow **117 MiB** on the SSD. Save the [RouterOS 1.99.1
provider][zip-provider] Linux AMD64 ZIP in `~/Downloads/`.

Run as your ordinary user from the **repository root** so mise
selects [OpenTofu 1.13.11][mise] and checks its download against
[mise.lock][mise-lock]. Stop on any error.

```sh
mise install opentofu
tofu=$(mise where opentofu)/tofu
archive=~/Downloads/terraform-provider-routeros_1.99.1_linux_amd64.zip
grep "$(sha256sum "$archive" | cut -d' ' -f1)" \
  infrastructure/network/sites/home/open-tofu/router-os/.terraform.lock.hcl
```

**Expect one matching line.** OpenTofu rechecks this hash.

Repeat the [image mount checks](#copy-to-the-dedicated-ssd),
including any `MAGNUM_OPUS_LAB_SSD` override.

```sh
cd /srv/magnum-opus/storage/ssd
findmnt --mountpoint "$PWD" --submounts --output TARGET,SOURCE
namei -l "$PWD/open-tofu"
```

For first setup, require a missing or empty `open-tofu/` on
the checked mount.

```sh
mkdir -p open-tofu
cp --update=none-fail "$tofu" "$archive" open-tofu/
chmod 500 open-tofu/tofu
chmod 400 open-tofu/*.zip
```

The [lab][adapter] rejects symlinks, extra hard links and
writable files. It checks execute permission on `tofu` but
doesn’t verify its contents. Return to the repository root to
[run the check](#choose-a-check).

## Read the evidence

Check the overall result first. If [inputs changed during the
run][inputs], the result is incomplete even if cleanup succeeded.
Check that the selected cases passed and their steps ran.
A skip during execution gives `ERROR`. Choosing to skip cases
during preflight gives `INCOMPLETE`. Both exit with status `1`.
A blocked step leaves its behaviour unverified.

- **Wiring.** Diskless, first boot and console checks connect
  ports 2, 3 and 4 to temporary virtual Ethernet links (TAPs),
  each in its own network namespace.
  The [worker] checks TAP ownership and rejects extra links,
  IP addresses and routes in any IPv4 or IPv6 table before
  configuring a link. QEMU normally runs in a fourth namespace
  with only loopback.
  An extra link or swapped handles must trigger the matching
  refusal before boot. An unrelated startup error fails the test.
- **[Apply wiring](#apply-the-saved-plan).** QEMU and OpenTofu
  share port 3’s namespace. A hub inside QEMU connects port 3
  to both OpenTofu’s TAP and a socket held by the worker.
  Ports 1, 2, 4 and 8 connect directly to worker sockets.
  The worker plays the internet side on port 1.
- **Diskless boot.** After `verified`, the worker waits for an
  explicit `boot` request before starting QEMU. Firmware runs
  from memory, sends a unique marker and halts. The worker
  requires the exact marker and a live guest for `ready`.
- **Diskless launcher loss.** The [controller] kills the relay
  in three separate runs. At `creating`, one TAP exists.
  At `verified`, boot permission is still pending. At
  `ready`, the guest has sent its marker. Each case requires
  confirmed cleanup, a surviving unrelated process and a fresh
  boot. A separate stall test fills the progress pipe and
  withholds the stop request to check the supervisor’s deadline.
- **[CHR first boot][boot].** Look for both a stop request and
  loss of the launcher relay at `ready`. Each requires a live QEMU
  process, the RouterOS 7.24.8 long-term banner and a fresh
  `CHR Login:` prompt on serial output, then confirmed cleanup.
  The lab sends no input and saves no console transcript.

### Check the CHR console

The two read-only cases and the OpenTofu case use a private serial
console on fresh, verified copies of the image.

**Only skip the password change on this isolated, disposable
guest. Never do this on a real network.** After the same version
and login prompt checks, the [worker][login] sends
`admin+ct250w` and an empty password. It declines to display
the software licence and sends Ctrl-C at the password change
prompt. The [login options][console] disable colours and
terminal detection and set the width to 250 columns.

- **`authenticated`** requires CHR to join two halves of a
  run-specific marker and print it with `:put`. Echoing the
  command cannot produce the complete marker. The first case
  kills the launcher relay here.
- **`identified`** requires a fresh login. A pass proves that
  [all nine roles][roles] match factory Ethernet interfaces by
  MAC address, but the report doesn’t list the names. Only ports
  2, 3 and 4 have TAPs. The second case requests a normal stop
  after the initial DHCP client matches the observed WAN interface.

Both read-only cases require confirmed disposal. They make no
RouterOS configuration changes and cannot prove connectivity,
provisioning or physical recovery.

### Apply the saved plan

Only [declared router inputs][apply-suite] reach OpenTofu.
Add new files there or the [offline check][mounts] fails.
[sandbox.py][sandbox] reserves addresses for [`DEVICES`][access].
If `dhcp_range` grows to include a stand-in, renumber it there.

The worker logs in, identifies interfaces and runs
[console.rsc][script] on a fresh CHR guest. [OpenTofu][tofu]
uses the real provider over [HTTPS][rest] through port 3.

1. Trust CHR’s certificate and save the first plan. The
   [check][matches] allows only unchanged imports and additions,
   at least one of each.
2. Trust a different certificate for the same address. The only
   error must be an unknown issuer on the router connection.
3. Apply **exactly the saved plan** to the same guest.
4. [Wait][delay] until no filter rule is marked `invalid`, then two
   more seconds for changed interface lists.
5. Plan again with the original certificate. Require **no changes**.
6. [Check traffic](#check-traffic) on the same guest. Only then
   can the worker report `applied`.

The [scenario][apply] also requires confirmed disposal.

### Check traffic

[access.py][access] follows the [network plan][policy]. Its
comments explain what to enter.

The [traffic check][traffic] plays one device per VLAN per port,
named devices and a host beyond the WAN gateway. Each tries all
router addresses and peers except those sharing its VLAN and port.

Each asks for an address. The lab reads only the **offer** and
never takes the lease. **Your own reservations never reach the lab.**
For `DEVICES`, expect the reserved address. Otherwise expect one
from the [VLAN file’s][vlans] `dhcp_range` or silence if absent.
Expect silence on the WAN and forbidden VLANs. Offers must name
the gateway as router, DNS and time server. CHR offers from the
top of a range, so the lab can’t confirm its bounds. The [offline
`services` test][dhcp] checks both ends on sample VLANs.

Each device asks for the time and both addresses (IPv4 and IPv6)
of a made-up name. The lab replaces `names.yaml` and skips reverse
lookups. Offline it can’t check Cloudflare’s TLS chain or CHR’s time.

Each tries WinBox, Telnet and ping by MAC address. The lab checks
only for a reply to the first packet. It never logs in. Only
WinBox from `MAC_WINBOX_VLAN` (Trusted) should get a reply.
An unknown VLAN name stops the lab before boot.

For IP the lab tries ping and the TCP and UDP ports in the table
and [CHR’s rules][login], plus one unlisted port per protocol.
For ranges it tries both ends and the first interior port absent
from the table, if any.

Tagged and untagged pings should get a gateway reply only where
`PORTS` allows them. For forbidden tags and for untagged traffic
on tagged-only ports, the lab also pings a peer on another port,
where there is one.

In **two of up to eight passes**, every allowed connection must
reach the right device and service and get a reply. For IP the lab
checks port, VLAN and source address (the WAN address after NAT).
Forbidden traffic must neither leave CHR nor get a reply.

Within each VLAN the lab tries individual addresses from rules
and samples both ends of address ranges and blocks. It can miss
rules limited to one internet address or part of a source VLAN.
The table can’t allow port forwards or `internet` as a source.

“Port unreachable” counts as a reply only for devices behind CHR.
CHR itself must answer. For a new UDP service on the router, add
a real request to `_udp_payload` in [packets.py](models/packets.py)
and let its first byte pass the filter in `_answer_ipv4`.
The lab can miss a forbidden service that ignores the request.

The [offline firewall test][ipv6] checks IPv6 is off. The traffic
check skips neighbour announcements, other protocols, speed,
unmanaged objects, reboots, interrupted applies and the RB5009.

### Read a failure report

Check `disposal` first. It tells you whether the lab confirmed
that the guest is gone. A failed check can still have confirmed
disposal. Reports contain no console text, run marker or MAC
addresses. The lab withholds OpenTofu output by design.

- **`disposal='not started'`** means this case launched no guest.
  If `error` says `wrong or missing`, fix each listed entry in
  [access.py][access] and recheck offline with
  `./bin/run-tests tests/components/tools/lab`.

  A missing image can give `error="FileNotFoundError: ..."`.
  Check [its path and checksum][prepare] and [both tools][tools]
  for missing files, write access or a non-executable `tofu`
  (permissions or a `noexec` mount).

  For `Unexpected line in a VLAN manifest.` check your edits to
  the [VLAN files][vlans]. The error names no file. Use no quotes,
  trailing comments or trailing spaces. Use two spaces under
  `dhcp_range:` and put `devices:` last. Add new settings to
  `VLAN_SETTING` in [sandbox.py][sandbox].
- **`disposal=confirmed`** means the lab stopped and reaped any
  guest it started. If the message starts with `Expected`,
  compare `last` and `reason` with the pair that follows. For
  `CHR readiness failed`, read `last` and `reason`. For
  `Result(...)`, read `error`.

  `Expected authenticated and launcher lost. last=verified,
  reason=launcher lost, disposal=confirmed`

  `last=verified` means the wiring passed, but the worker
  hasn’t confirmed the requested console goal.

  - Here `reason=launcher lost` matches, but the relay died too
    early. The test expects to lose it **after login**.
  - `reason=deadline` means the [launch time limit][limits] expired.
    For `applied`, check `pvid=90` on port 3 in [console.rsc][script].
    A wrong PVID cuts OpenTofu off until the deadline.
    A missing value or bracket can leave CHR waiting for input.
    Router code that [tags Trusted][tags] on port 3 cuts OpenTofu
    off during apply. After a RouterOS upgrade, check
    [`CHR_PROMPT`][worker] first.

    - **Could it be a new firewall rule?** Yes, if RouterOS keeps
      it `invalid`, for example with a bridge port as
      `in_interface`. Apply succeeds and the next plan is empty,
      but the lab waits for the rule until the deadline.
      An added accept rule can’t lock OpenTofu out. For a lockout,
      check [`administration-from-trusted`][input] for TCP 443 to
      `10.10.99.1`, then [replies and order][filter].

  - `reason=console failed` means [unexpected output][replies]
    during login, identification, setup, OpenTofu, reading rules
    or checking traffic. For `applied`, check [console.rsc][script].

  Only `applied` can report the following failures.

  - `reason=plan failed` covers setup and all three plans. After a
    provider upgrade, check `UNKNOWN_AUTHORITY_ERROR` in
    [open_tofu.py][tofu].

    1. From the repository root, repeat the [grep][tools]
       with `archive` set to the ZIP in `open-tofu/` on the SSD.
    2. Match [imports.tf][imports] names to [console.rsc][script].
    3. Check that `www-ssl` uses the exported certificate and
       [the provider][provider] uses HTTPS.
    4. Match the `opentofu` account to `router_username` in
       [open_tofu.py][tofu]. Check its group has `api` and `rest-api`.
    5. Check that each device named in a rule has a stand-in
       under its VLAN in [`DEVICES`][access].

  - `reason=plan differs` means the first plan lacks imports or
    additions, or proposes changes, replacements or deletions.
    Compare [console.rsc][script] with [router code][router].
  - `reason=wrong certificate accepted` is a **security problem**.
    OpenTofu connected despite trusting another certificate.
    Stop and check the provider and [its settings][provider].
  - `reason=apply failed` means the apply ended with an error or
    was killed. Start with your latest [router code][router] change.
    RouterOS can refuse what the plan accepted, such as a duplicate
    WAN address.
    If you edited [console.rsc][script], check that the `opentofu`
    group still has `write`.
  - `reason=changes remain` means the plan after apply still wants
    changes. Check the [router code][router] for values RouterOS
    stores or reports differently.
  - `reason=traffic differs: ` counts one difference per fault
    for each source and target pair. It lists up to five entries
    separated by `;` and six services per entry, then `and N more`.
    `anything` means ping and every TCP and UDP port tried.

    - `trusted to router 10.10.90.1 got 10.10.90.200 (address)`
      means an unexpected DHCP offer. Check the range or reservation.
      `blocked (address)` means no reply. `with wrong gateway` flags
      a bad or missing gateway. `wrong DNS` and `wrong NTP` likewise.
    - `udp 53` expects the gateway’s IPv4 address. `udp 53 AAAA`
      asks for IPv6 and accepts an empty answer without errors.
      If only that fails, check the `dead_end` records and route in
      [dns.tf][dns]. A missing route flags only some devices.
      `udp 123` needs any reply to a time request.
    - `personal to 10.10.40.11 open (tcp 8123)` means unexpected
      delivery or reply. Look for that address in the rules.
    - `blocked` means the lab missed delivery or got no acceptable
      reply. Check the default route for internet traffic and
      the listening service for TCP to CHR.
    - `from 10.10.40.204` means the wrong source. Check NAT.
      A redirect adds the actual destination or service, such as
      `to 10.10.40.11` or `on udp 30000`.
    - `router 10.10.99.1` means CHR itself. For `port_… as …`,
      check `PORTS` and [switching][tags].
    - `guests to router by MAC address open (Telnet, WinBox, ping)`
      means all three MAC services answered Guests.
    - `trusted to router by MAC address blocked (WinBox)` means
      Trusted got no MAC WinBox reply.

    Compare both the [table][access] and [router code][router]
    with [access.md][policy]. Correct whichever disagrees.

    An incomplete check reports `CHR stopped taking packets`,
    `fewer than two complete passes` or `more than 12000 connections`.
- **`disposal='unconfirmed'`** in `Result(...)` can mean CHR
  exited, closed its serial output or exceeded the output limit
  before the [worker saw the stop](#trace-cleanup). It can also
  mean the lab protocol broke or the worker failed to shut down
  cleanly after `console failed`. The runner keeps the marker.

The runner removes guest disks only after the guest is gone.
If you see **`Scenario cleanup unconfirmed`**, [check the pending
launch][pending] even with `disposal=confirmed` or no `disposal`
at all.

## Trace cleanup

Before starting the test worker, the scheduler creates a
`.pending` marker for every lab case that passed preflight.
The [scenario controller][controller] calls `before_boot()` for
exclusive permission before each launch. The [lab runner][lifetime]
starts a **launcher relay** and an independent **[supervisor]**.
Only the relay writes requests to the supervisor. The lab runner
stays alive to check the result.

**Leave the dedicated mount, image, tools and run paths alone until
cleanup finishes.** A replacement directory can have the same
path, owner and `0700` permissions. Waiting until cleanup to
notice the swap could leave a guest disk in the wrong directory.

For CHR, the supervisor requires the granted path and the
original directory’s device and inode numbers. The [image
adapter][adapter] must match both numbers against the directory
it opens before accessing the image or creating a disk. This
check cannot protect against malicious changes by a process
running under your account.

Each CHR boot gets a fresh disk in `runs/<run-id>/`. The
supervisor passes the open file to Bubblewrap with `--bind-fd`
at `/disk.raw` and closes its copy of the handle after spawning
the child. The sandbox sees neither the source image nor the
host directories.

1. The supervisor owns the [Bubblewrap child][sandbox]. On a
   stop request, relay loss or deadline, the supervisor closes
   the control pipe to the [worker] inside the sandbox.
2. The worker drops setup privileges before boot. Once it sees
   the control pipe close, **stopping takes priority**. It sends
   no more input and stops reading the console. During a
   [tofu command][tofu], it kills that process group. If QEMU
   started, it must still be running, stop when asked and exit
   cleanly.
   The worker reaps it, then releases the TAP and namespace
   handles. It sends no RouterOS shutdown command.
3. For normal or interrupted runs, the [supervisor checks][cleanup]
   require `closed`, exit status zero and closed output pipes.
   If these checks succeed, disposal is confirmed even if serial
   output closed at the same instant as the control pipe.
   If control closes early, the worker can report `closed`
   without reaching its goal. This confirms cleanup only.

If you [press Ctrl+C in the test runner][drain], allow time
for the supervisor to return cleanup evidence. The longer
wait covers the [console launch limit][limits] plus 10 seconds
for [startup and cleanup][lifetime].

If the lab runner catches an interruption, it closes the relay’s
input first, waits for the relay to exit, then waits for the
supervisor’s result. Both waits have time limits.
See the [interruption tests][interruptions].

The controller calls `disposed()` after confirming cleanup or
that nothing launched, even if the test failed. The scheduler
still waits for the test worker’s results and confirmed exit
before removing guest disks and clearing markers.
Account for the test worker, relay, supervisor, sandbox worker,
QEMU guest, OpenTofu, provider, TAP handles, network namespaces
and any remaining disks. A stopped runner alone cannot confirm
disposal.

The simulated failure test first confirms real disposal. It
then adds `cleanup_error` to a copy of the result and checks
that the runner rejects the altered evidence.

## Upgrade RouterOS or the provider

**No lab test needs editing for a version change alone.**

- **RouterOS** — update `IMAGE` and the raw `IMAGE_SHA256` in
  [chr_image.py][adapter] and `CHR_PROMPT` in [worker.py][worker].
  CHR 7.25.3 printed no label, just `MikroTik 7.25.3`. If the image
  size changes, update `IMAGE_BYTES` and `guest_disk_mib` in the
  [boot][chr-manifest], [console][console-suite] and
  [apply][apply-suite] manifests.
- **Provider** — change `version` in [versions.tf][versions]. Run
  `tofu init -backend=false -upgrade` in the [router folder][router]
  to refresh [the lockfile][lockfile]. Then update `PROVIDER_ARCHIVE`
  in [chr_image.py][adapter].

Update versions, links and checksums in [Prepare the CHR
image][prepare] and [Prepare OpenTofu][tools]. The [test][pins]
compares versions offline (image with prompt, ZIP with lockfile).

With no active run, recheck the mount and prepare the replacement
[image][prepare] or [OpenTofu files][tools]. Use `rm -f` only on
the file being replaced. Copy and set permissions on it alone.

Only **`./bin/run-tests --scenarios`** shows if the upgrade works.

## After a workstation update

If startup fails, check the [sandbox] and its [allowlist][runtime].
The sandbox mounts individual runtime files read-only. A missing
library should stop startup. Keep the rest of `/usr/lib64/` outside.

Review the worker’s Python imports under `-ISB`. Use `readelf -d`
to follow the dependencies of Python, `ip`, QEMU and Python
extensions recursively. Keep the names the loader requests.
Check the [mount rules][mounts] offline, then repeat the opt-in
scenarios to check the actual runtime.

[upgrade]: #upgrade-routeros-or-the-provider
[pins]: ../../tests/components/tools/lab/adapters/test_chr_image.py
[tags]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/switching/vlans.tf
[report]: ../../documents/knowledge/guides/development/test-runner.md
[resources]:
  ../../documents/knowledge/guides/development/test-runner.md#check-scenario-resources
[scheduler]:
  ../../documents/knowledge/guides/development/test-runner.md#which-scenarios-can-overlap
[manifest]: ../../tests/scenarios/tools/lab/manifest.json
[chr-manifest]:
  ../../tests/scenarios/infrastructure/network/router-os/manifest.json
[console-suite]:
  ../../tests/scenarios/infrastructure/network/router-os-console/manifest.json
[apply]:
  ../../tests/scenarios/infrastructure/network/router-os-open-tofu/test_apply.py
[apply-suite]:
  ../../tests/scenarios/infrastructure/network/router-os-open-tofu/manifest.json
[tools]: #prepare-opentofu
[mise]: ../../.config/mise.toml
[mise-lock]: ../../.config/mise.lock
[zip-provider]:
  https://github.com/terraform-routeros/terraform-provider-routeros/releases/tag/v1.99.1
[tofu]: adapters/open_tofu.py
[input]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/firewall/input.tf
[filter]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/firewall/filter.tf
[delay]:
  ../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/README.md#firewall-rules-and-nat
[rest]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/README.md#why-rest
[matches]: models/first_plan.py
[access]: models/access.py
[traffic]: adapters/traffic.py
[policy]:
  ../../documents/work/items/infrastructure/network/WI-0004-rebuild-the-home-network/access.md
[ipv6]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/tests/firewall.tftest.hcl
[vlans]: ../../infrastructure/network/sites/home/vlans/
[dhcp]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/tests/topology.tftest.hcl
[dns]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/services/dns.tf
[router]: ../../infrastructure/network/sites/home/open-tofu/router-os/
[script]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/first-run/console.rsc
[imports]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/first-run/imports.tf
[provider]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/providers.tf
[versions]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/versions.tf
[lockfile]:
  ../../infrastructure/network/sites/home/open-tofu/router-os/.terraform.lock.hcl
[boot]:
  ../../tests/scenarios/infrastructure/network/router-os/test_boot.py
[prepare]: #prepare-the-chr-image
[limits]: #choose-a-check
[replies]:
  ../../tests/components/tools/lab/adapters/test_chr_console.py
[console]: https://manual.mikrotik.com/docs/management-tools/console/
[login]: adapters/chr_console.py
[roles]: models/chr_interfaces.py
[drain]:
  ../../documents/knowledge/guides/development/test-runner.md#ctrlc
[vendor]: https://mikrotik.com/download/chr
[zip]:
  https://download.mikrotik.com/routeros/7.24.8/chr-7.24.8.img.zip
[mount]: ../test-runner/execution/guest_storage.py
[adapter]: adapters/chr_image.py
[history]:
  ../../documents/knowledge/guides/development/test-runner.md#find-a-saved-run
[inputs]:
  ../../documents/knowledge/guides/development/test-runner.md#check-for-changed-inputs
[locks]:
  ../../documents/knowledge/guides/development/test-runner.md#resolve-a-lock-conflict
[pending]:
  ../../documents/knowledge/guides/development/test-runner.md#check-a-pending-launch
[scope]:
  ../../documents/knowledge/guides/development/test-runner.md#select-scenario-directories
[offline]: ../../tests/components/tools/lab/
[cases]: ../../tests/scenarios/tools/lab/test_isolation.py
[controller]: ../../tests/scenarios/tools/lab/lifetime.py
[lifetime]: execution/lifetime.py
[interruptions]:
  ../../tests/components/tools/lab/execution/test_lifetime.py
[supervisor]: execution/supervisor.py
[sandbox]: adapters/sandbox.py
[worker]: adapters/worker.py
[runtime]: adapters/runtime.txt
[mounts]: ../../tests/components/tools/lab/adapters/test_sandbox.py
[cleanup]:
  ../../tests/components/tools/lab/execution/test_supervisor.py
