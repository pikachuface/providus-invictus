# Check local KVM isolation and cleanup

Use a diskless guest to check the virtual cables and what
happens if the launcher disappears.

**Use trusted code and synthetic data only.** The sandbox shares
the workstation kernel. The guest runs a short piece of firmware
from memory. It sends a unique marker and halts. The guest
uses no disk image or operating system.

<details open>
<summary><strong>Contents</strong></summary>

- [Choose a check](#choose-a-check)
- [Read the evidence](#read-the-evidence)
- [Trace cleanup](#trace-cleanup)
- [After a workstation update](#after-a-workstation-update)

</details>

## Choose a check

Run either command from the repository root as an ordinary user.
Both replace the [test report][report] at
`.cache/test-runner/overview.md`.

- **Offline only** — `./bin/run-tests tests/lab` runs the
  [lab tests][offline] without starting a VM. These tests use
  substitutes for the sandbox and guest.
- **All scenarios** — `./bin/run-tests --scenarios` includes
  the [KVM checks][cases]. Use the flag alone. Ordinary runs
  skip these checks even if you select their directory.

The KVM checks expect this workstation’s x86-64 Linux setup.

- Permission to create user, PID, mount and network namespaces
  with Bubblewrap as an ordinary user.
- Read and write access to `/dev/kvm` and `/dev/net/tun`.
- `bwrap`, `python3` (3.13), `ip` and `qemu-system-x86_64` in
  `/usr/bin/` with the [listed runtime files][runtime] under
  `/usr/lib64/`.

Missing prerequisites are errors. If KVM is unavailable, use
the offline check. No downloads, installs or `sudo`.

## Read the evidence

Look for [the isolation tests][cases] in the report. Check that
the cases passed and their steps ran. With `--scenarios` the
runner reports skips as errors. A blocked step leaves its
behaviour unverified.

- **Wiring.** Each of ports 2, 3 and 4 gets one temporary
  virtual Ethernet link (TAP) in its own network namespace.
  QEMU runs in a fourth with only loopback. Before boot the
  worker checks TAP ownership and rejects extra links, IP
  addresses and routes in any IPv4 or IPv6 table.
  An extra link or swapped handles must trigger the matching
  refusal before boot. An unrelated startup error fails the test.
- **Boot.** `ready` requires the exact marker from a running
  QEMU process. This checks guest execution. It does not test
  packet delivery or probe the live network.
- **Interruption.** The tests kill a [launcher process][lifetime]
  after the first TAP and, separately, after `ready`. Each case
  requires cleanup, a surviving unrelated test process and a
  fresh boot. Another case fills the progress pipe and withholds
  the stop request to check the supervisor’s deadline.

No provider runs here. Recovery from an interrupted provisioning
operation remains untested.

## Trace cleanup

Only the test launcher holds the write end of its pipe. When
it dies, the supervisor can detect the loss without a message.

1. The [supervisor] closes the [sandbox] worker’s control pipe
   on a stop request, launcher loss or deadline.
2. The [worker] drops setup privileges before launching QEMU.
   On shutdown it waits for any guest it started to stop, then
   releases the TAP and namespace handles.
3. For a normal or interrupted run, the supervisor expects
   `closed`, exit status zero and closed output pipes. A
   `cleanup_error` means cleanup could not be confirmed, even
   if the guest reached `ready`. One test injects a failure
   after disposal to check that it gets reported. See the
   [offline supervisor tests][cleanup] for missing evidence.

## After a workstation update

If startup fails, check the [sandbox] and its [allowlist][runtime].
The sandbox mounts individual files read-only. A missing library
should stop startup. Keep the rest of `/usr/lib64/` outside.

Review the worker’s Python imports under `-ISB`. Use `readelf -d`
to follow the dependencies of Python, `ip`, QEMU and Python
extensions recursively. Keep the names the loader requests.
Check the [mount rules][mounts] offline, then repeat the opt-in
scenarios to check the actual runtime.

[report]: ../../documents/knowledge/guides/development/test-runner.md
[offline]: ../../tests/lab/
[cases]: ../../tests/scenarios/lab/test_isolation.py
[lifetime]: ../../tests/scenarios/lab/lifetime.py
[supervisor]: execution/supervisor.py
[sandbox]: adapters/sandbox.py
[worker]: adapters/worker.py
[runtime]: adapters/runtime.txt
[mounts]: ../../tests/lab/adapters/test_sandbox.py
[cleanup]: ../../tests/lab/execution/test_supervisor.py
