# Check local KVM isolation and cleanup

Use a diskless guest to check the virtual cables and how the
lab shuts down if the launcher relay disappears.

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

Run these checks from the repository root as an ordinary user.
These runs share the [cached report][report] at
`.cache/test-runner/overview.md`. To review an earlier guest
run after an offline check, open its [saved report][history].
A [lock conflict][locks] stops the new run before it replaces
the cached report.

- **Offline only** — `./bin/run-tests tests/components/tools/lab`
  runs the [lab component tests][offline] without starting a VM.
  These tests use substitutes for the sandbox and guest.
- **Lab scenarios only** — run the [KVM checks][cases] with
  `./bin/run-tests --scenarios tests/scenarios/tools/lab`.
  Without the flag, that directory alone gives `ZERO TESTS`
  and exits `1`.
- **All scenarios** — `./bin/run-tests --scenarios` includes
  every scenario in the checkout. Keep component and scenario
  paths in [separate commands][scope].

The [lab manifest][manifest] estimates **512 MiB of RAM and
8 MiB of scratch space** per diskless case. All eight cases
share one file, so the [scheduler] runs them one at a time.
Check the [resource limits and choices][resources] before starting.

The KVM checks expect this workstation’s x86-64 Linux setup.

- Permission to create user, PID, mount and network namespaces
  with Bubblewrap as an ordinary user.
- Read and write access to `/dev/kvm` and `/dev/net/tun`.
- `bwrap`, `python3` (3.13), `ip` and `qemu-system-x86_64` in
  `/usr/bin/` with the [listed runtime files][runtime] under
  `/usr/lib64/`.

Missing prerequisites give `ERROR` and exit status `1`. If KVM
is unavailable, use the offline check. No downloads, installs
or `sudo`.

## Read the evidence

Check the overall result first. If [inputs changed during the
run][inputs], the result is incomplete even if every guest shut
down cleanly. Find [the isolation tests][cases] in the report
and check that the cases passed and their steps ran. A skip
during execution gives `ERROR`. Choosing to skip cases during
preflight gives `INCOMPLETE`. Both exit with status `1`.
A blocked step leaves its behaviour unverified.

- **Wiring.** Each of ports 2, 3 and 4 gets one temporary
  virtual Ethernet link (TAP) in its own network namespace.
  QEMU runs in a fourth with only loopback. Before boot the
  worker checks TAP ownership and rejects extra links, IP
  addresses and routes in any IPv4 or IPv6 table.
  An extra link or swapped handles must trigger the matching
  refusal before boot. An unrelated startup error fails the test.
- **Boot.** After `verified`, the worker waits for an explicit
  `boot` request before starting QEMU. It reports `ready` only
  after receiving the exact marker from a running guest. This
  checks guest execution without testing packet delivery or
  probing the live network.
- **Launcher loss.** The [scenario controller][controller] kills
  the relay in three separate runs. At `creating`, one TAP
  exists. At `verified`, boot permission is still pending. At
  `ready`, the guest has sent its marker. Each case requires
  confirmed cleanup, a surviving unrelated process and a fresh
  boot. A separate stall test fills the progress pipe and
  withholds the stop request to check the supervisor’s deadline.

No provider runs here. Recovery from an interrupted provisioning
operation remains untested.

## Trace cleanup

Before starting the test worker, the scheduler creates a
`.pending` marker for every lab case that passed preflight.
The [scenario controller][controller] calls `before_boot()` for
exclusive permission before each launch. The [lab runner][lifetime]
starts a **launcher relay** and an independent **[supervisor]**.
Only the relay writes requests to the supervisor. The lab runner
stays alive to check the result.

1. The supervisor owns the [Bubblewrap child][sandbox]. On a
   stop request, relay loss or deadline, the supervisor closes
   the control pipe to the [worker] inside the sandbox.
2. The worker drops setup privileges before boot. On shutdown
   it stops and waits for any guest it started, then releases
   the TAP and namespace handles.
3. For normal or interrupted runs, the [supervisor checks][cleanup]
   require `closed`, exit status zero and closed output pipes.

If the lab runner catches an interruption, it closes the relay’s
input first, waits for the relay to exit, then waits for the
supervisor’s result. Both waits have time limits.
See the [interruption tests][interruptions].

The controller calls `disposed()` after confirming cleanup or
that nothing launched, even if the test failed. The scheduler
still waits for the test worker’s results and confirmed exit
before clearing markers. If a marker remains, [check the pending
launch][pending] before retrying. Account for the test worker,
relay, supervisor, sandbox worker, QEMU guest, TAP handles and
network namespaces. A stopped runner alone cannot confirm disposal.

The simulated failure test first confirms real disposal. It
then adds `cleanup_error` to a copy of the result and checks
that the runner rejects the altered evidence.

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
[resources]:
  ../../documents/knowledge/guides/development/test-runner.md#check-scenario-resources
[scheduler]:
  ../../documents/knowledge/guides/development/test-runner.md#which-scenarios-can-overlap
[manifest]: ../../tests/scenarios/tools/lab/manifest.json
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
