# Check local KVM isolation and cleanup

Check the virtual cables and guest cleanup with a diskless VM,
or boot MikroTik Cloud Hosted Router (CHR) to check its login
prompt or verify its Ethernet interfaces.

**Use trusted code and synthetic data only.** The sandbox shares
the workstation kernel. Keep private data and live networks out
of the lab.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose a check](#choose-a-check)
- [Prepare the CHR image](#prepare-the-chr-image)
  - [Verify the download](#verify-the-download)
  - [Copy to the dedicated SSD](#copy-to-the-dedicated-ssd)
- [Read the evidence](#read-the-evidence)
  - [Check the CHR console](#check-the-chr-console)
  - [Read a failure report](#read-a-failure-report)
- [Trace cleanup](#trace-cleanup)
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
  runs the [lab component tests][offline] without starting a VM.
  These tests use substitutes for the sandbox and guest.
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

- **All scenarios** — `./bin/run-tests --scenarios` includes
  first boot and console login. You need the dedicated SSD
  mount and prepared image.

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

For either pair on a separate guest filesystem, start with
**at least 384 MiB free** after placing the source image. Allow
extra space for filesystem overhead. The first 128 MiB disk
remains while the runner checks for the full 256 MiB free
before the second boot. If the filesystem also holds scratch
files or reports, [include their space too][resources].

The [supervisor] allows **10 seconds per diskless or first boot
launch** and **40 seconds per console launch**. In the three
diskless cases that kill the relay, the second launch gets
its own time limit.

The KVM checks expect this workstation’s x86-64 Linux setup.

- Permission to create user, PID, mount and network namespaces
  with Bubblewrap as an ordinary user.
- Read and write access to `/dev/kvm` and `/dev/net/tun`.
- `bwrap`, `python3` (3.13), `ip` and `qemu-system-x86_64` in
  `/usr/bin/` with the [listed runtime files][runtime] under
  `/usr/lib64/`.
- **CHR only** also needs `bwrap` with `--bind-fd` and
  `/usr/share/qemu/bios-256k.bin`.

The tests never download or install anything. If a prerequisite
is missing, use the offline check.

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

## Read the evidence

Check the overall result first. If [inputs changed during the
run][inputs], the result is incomplete even if cleanup succeeded.
Check that the selected cases passed and their steps ran.
A skip during execution gives `ERROR`. Choosing to skip cases
during preflight gives `INCOMPLETE`. Both exit with status `1`.
A blocked step leaves its behaviour unverified.

- **Wiring.** Each of ports 2, 3 and 4 gets one temporary
  virtual Ethernet link (TAP) in its own network namespace.
  QEMU runs in a fourth with only loopback. Before boot the
  worker checks TAP ownership and rejects extra links, IP
  addresses and routes in any IPv4 or IPv6 table.
  An extra link or swapped handles must trigger the matching
  refusal before boot. An unrelated startup error fails the test.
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

Both cases use a private serial console on fresh, verified copies
of the image.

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

Both cases require confirmed disposal. These checks make no
RouterOS configuration changes. They cannot prove network access,
forwarding, OpenTofu provisioning or physical router recovery.

### Read a failure report

Check `disposal` first. It tells you whether the lab confirmed
that the guest is gone. A failed check can still have confirmed
disposal. Reports contain no console text, run marker or MAC
addresses.

- **`disposal='not started'`** means this case launched no guest.
  Read `error` for the cause. A missing image can give
  `error="FileNotFoundError: ..."`. If the image is missing
  or invalid, [check its path and checksum][prepare].
- **`disposal=confirmed`** means the lab stopped and reaped any
  guest it started. If the message starts with `Expected`,
  compare `last` and `reason` with the pair that follows. For
  `CHR readiness failed`, read `last` and `reason`. For
  `Result(...)`, read `error`.

  `Expected authenticated and launcher lost. last=verified,
  reason=launcher lost, disposal=confirmed`

  `last=verified` means the wiring passed, but the requested
  login or interface match remains unproved.

  - Here `reason=launcher lost` matches, but the relay died too
    early. The test expects to lose it **after login**.
  - `reason=deadline` means the [launch time limit][limits] ran out.
  - `reason=console failed` means CHR answered, but the worker
    rejected the login or interface match. The report can’t tell
    you which reply was wrong. See the [expected replies][replies].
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

**Leave the dedicated mount, image and run paths alone until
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
   no more input and stops reading the console. If QEMU started,
   it must still be running, stop when asked and exit cleanly.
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
QEMU guest, TAP handles, network namespaces and any remaining
disks. A stopped runner alone cannot confirm disposal.

The simulated failure test first confirms real disposal. It
then adds `cleanup_error` to a copy of the result and checks
that the runner rejects the altered evidence.

## After a workstation update

If startup fails, check the [sandbox] and its [allowlist][runtime].
The sandbox mounts individual runtime files read-only. A missing
library should stop startup. Keep the rest of `/usr/lib64/` outside.

Review the worker’s Python imports under `-ISB`. Use `readelf -d`
to follow the dependencies of Python, `ip`, QEMU and Python
extensions recursively. Keep the names the loader requests.
Check the [mount rules][mounts] offline, then repeat the opt-in
scenarios to check the actual runtime.

[report]: ../../documents/knowledge/guides/development/test-runner.md
[resources]:
  ../../documents/knowledge/guides/development/test-runner.md#check-scenario-resources
[scheduler]:
  ../../documents/knowledge/guides/development/test-runner.md#which-scenarios-can-overlap
[manifest]: ../../tests/scenarios/tools/lab/manifest.json
[chr-manifest]:
  ../../tests/scenarios/infrastructure/network/router-os/manifest.json
[console-suite]:
  ../../tests/scenarios/infrastructure/network/router-os-console/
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
