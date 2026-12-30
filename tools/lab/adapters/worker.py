"""Run only as the init process of the disposable sandbox."""

import ctypes
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
from contextlib import ExitStack


HOSTNAME = "kvm-smoke"
WORKSTATION = "port_3_personal_workstation"
TAP_PORTS = {
    "port_2_access_point":         2,
    WORKSTATION:                   3,
    "port_4_proxmox_server":       4,
}
PORTS = tuple(TAP_PORTS.values())
# The workstation is personal-workstation in vlans/trusted.yaml.
WORKSTATION_CIDR = "10.10.90.10/24"
WORKSTATION_GATEWAY = "10.10.90.1"
MANAGEMENT_SUBNET = "10.10.99.0/24"
CONSOLE_GOALS = ("authenticated", "identified", "applied")
NETWORK = "/proc/self/ns/net"
STANDARD_FDS = {0, 1, 2}
MAX_DIAGNOSTIC = 1024
# A late failure and the disposal receipt share one pipe.
MAX_LINE = MAX_DIAGNOSTIC - len(b"\nclosed\n")
CHILD_TIMEOUT_SECONDS = 2
CHR_BIOS = "/bios.bin"
CHR_DISK = "/disk.raw"
CHR_MEMORY_MIB = 512

# Linux x86-64, linux/if_tun.h and struct ifreq.
TUNSETIFF      = 0x400454CA
TUNGETIFF      = 0x800454D2
TUNGETDEVNETNS = 0x54E3
IFF_TAP        = 0x0002
IFF_NO_PI      = 0x1000
IFF_TUN_EXCL   = 0x8000
IFREQ = struct.Struct("16sH22x")

CAP_NET_ADMIN = 12
CAP_SYS_ADMIN = 21
SETUP_CAPS = (1 << CAP_NET_ADMIN) | (1 << CAP_SYS_ADMIN)
CAPABILITY_VERSION_3 = 0x20080522
PR_SET_NO_NEW_PRIVS = 38


class Refused(Exception):
    """The specific synthetic wiring fault was detected."""


def validate(marker, fault, mode=None):
    if type(marker) is not str or not re.fullmatch(
        "[0-9a-f]{16}", marker
    ):
        raise ValueError("Expected 16 lowercase hex digits.")
    if type(fault) is not str or fault not in (
        "", "extra-link", "swap"
    ):
        raise ValueError("Unknown synthetic fault.")
    if mode is None:
        return
    if type(mode) is not str or mode not in ("chr", *CONSOLE_GOALS):
        raise ValueError("Unknown CHR mode.")
    if fault:
        raise ValueError("Expected CHR without synthetic faults.")


def status():
    with open("/proc/self/status") as source:
        return dict(line.split(":", 1) for line in source)


def check_pipes():
    # The temporary descriptor used by listdir is already closed.
    directory = "/proc/self/fd"
    pipes = set()
    for name in os.listdir(directory):
        try:
            target = os.readlink(f"{directory}/{name}")
        except FileNotFoundError:
            continue
        is_pipe = target.startswith("pipe:[")
        if int(name) not in STANDARD_FDS or not is_pipe:
            raise ValueError("Unexpected descriptor.")
        pipes.add(target)
    if len(pipes) != len(STANDARD_FDS):
        raise ValueError("Expected three private pipes.")


def check_sandbox():
    if (
        __file__ != "/worker.py"
        or not sys.flags.isolated
        or not sys.flags.no_site
        or os.getpid() != 1
        or os.getppid() != 0
        or not os.geteuid()
        or os.uname().nodename != HOSTNAME
        or os.getcwd() != "/"
    ):
        raise ValueError("Expected private sandbox.")
    if int(status()["CapEff"], 16) != SETUP_CAPS:
        raise ValueError("Expected namespace setup capabilities.")
    check_pipes()

    # A caller may have blocked or ignored signals. Restore the
    # defaults for children, leaving Python's SIGPIPE handling to
    # subprocess.restore_signals.
    for number in signal.valid_signals():
        if number == signal.SIGPIPE:
            continue
        if signal.getsignal(number) == signal.SIG_IGN:
            signal.signal(number, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_SETMASK, [])


def drop_privileges():
    libc = ctypes.CDLL(None)
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0):
        raise ValueError("Cannot set no_new_privs.")

    # Version 3 has two words per capability set. PID 0 is self.
    header = struct.pack("Ii", CAPABILITY_VERSION_3, 0)
    empty = struct.pack("6I", 0, 0, 0, 0, 0, 0)
    if libc.capset(header, empty):
        raise ValueError("Cannot clear capabilities.")

    fields = status()
    if int(fields["NoNewPrivs"]) != 1:
        raise ValueError("Privilege gain still possible.")
    for key in ("CapEff", "CapPrm", "CapInh", "CapAmb"):
        if int(fields[key], 16):
            raise ValueError("Setup capabilities remain.")


def own(stack, fd):
    stack.callback(os.close, fd)
    return fd


def new_network(stack):
    os.unshare(os.CLONE_NEWNET)
    return own(stack, os.open(NETWORK, os.O_RDONLY))


def new_tap(stack, name):
    import fcntl

    fd = own(stack, os.open("/dev/net/tun", os.O_RDWR))
    flags = IFF_TAP | IFF_NO_PI | IFF_TUN_EXCL
    fcntl.ioctl(fd, TUNSETIFF, IFREQ.pack(name, flags))
    return fd


def tap_namespace(fd):
    import fcntl

    result = fcntl.ioctl(fd, TUNGETIFF, bytes(IFREQ.size))
    name, flags = IFREQ.unpack(result)
    expected_flags = IFF_TAP | IFF_NO_PI
    if name.rstrip(b"\0") != b"tap0" or flags != expected_flags:
        raise ValueError("Expected a temporary TAP.")

    # All endpoints deliberately use the same name and may have
    # the same link index. Ask the driver which network owns it.
    network = fcntl.ioctl(fd, TUNGETDEVNETNS)
    try:
        return os.fstat(network).st_ino
    finally:
        os.close(network)


def check_bindings(disconnected, endpoints, bindings):
    networks = {disconnected, *endpoints}
    if len(endpoints) != len(PORTS):
        raise ValueError("Expected three endpoints.")
    if len(networks) != len(PORTS) + 1:
        raise ValueError("Expected four distinct networks.")
    if bindings == [endpoints[1], endpoints[0], endpoints[2]]:
        raise Refused("swap")
    if bindings != endpoints:
        raise ValueError("Unexpected TAP binding.")


def ip(*args):
    result = subprocess.run(
        ["/usr/bin/ip", "-j", *args],
        env={},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=CHILD_TIMEOUT_SECONDS,
        check=True,
    )
    # Changes print nothing.
    return json.loads(result.stdout) if result.stdout else None


def check_routes():
    for family in ("-4", "-6"):
        if ip(family, "route", "show", "table", "all") != []:
            raise ValueError("Unexpected route.")


def check_links(links, endpoint):
    names = []
    for link in links:
        name = link["ifname"]
        names.append(name)
        if link.get("addr_info") or "master" in link:
            raise ValueError("Unexpected address or master.")
        if ("LOOPBACK" in link["flags"]) != (name == "lo"):
            raise ValueError("Unexpected loopback device.")

    if endpoint and sorted(names) == ["extra", "lo", "tap0"]:
        raise Refused("extra-link")
    expected = ["lo", "tap0"] if endpoint else ["lo"]
    if sorted(names) != expected:
        raise ValueError("Unexpected link inventory.")


def inspect_network(fd, endpoint):
    if os.stat(NETWORK).st_ino != os.fstat(fd).st_ino:
        raise ValueError("Wrong network selected.")
    check_routes()
    check_links(ip("address", "show"), endpoint)


def authorised(event, expected):
    print(event, flush=True)
    reply = sys.stdin.buffer.readline(len(expected) + 1)
    if reply == b"":
        return False
    if reply != expected:
        raise ValueError(f"Unexpected reply to {event}.")
    return True


def wire(stack, fault, mode):
    # The outer bwrap network may belong to another user
    # namespace. Create one we can return to after each TAP.
    disconnected = new_network(stack)
    endpoints = []
    taps = []
    for port in PORTS:
        endpoints.append(new_network(stack))
        taps.append(new_tap(stack, b"tap0"))
        if port == PORTS[0]:
            if not authorised("creating", b"continue\n"):
                return None
            if fault == "extra-link":
                new_tap(stack, b"extra")
        os.setns(disconnected, os.CLONE_NEWNET)

    if fault == "swap":
        taps[0], taps[1] = taps[1], taps[0]

    for endpoint in endpoints:
        os.setns(endpoint, os.CLONE_NEWNET)
        inspect_network(endpoint, True)
        os.setns(disconnected, os.CLONE_NEWNET)
    inspect_network(disconnected, False)
    check_bindings(
        os.fstat(disconnected).st_ino,
        [os.fstat(fd).st_ino for fd in endpoints],
        [tap_namespace(fd) for fd in taps],
    )
    if fault:
        raise ValueError("Fault escaped validation.")
    if mode == "applied":
        networks = dict(zip(TAP_PORTS, endpoints))
        _become_workstation(networks[WORKSTATION])
    return taps


def _become_workstation(endpoint):
    # The only external link here is the guest’s own port 3.
    # Both QEMU and OpenTofu run here after dropping privileges.
    os.setns(endpoint, os.CLONE_NEWNET)
    ip("address", "add", WORKSTATION_CIDR, "dev", "tap0")
    ip("link", "set", "tap0", "up")
    ip("route", "add", MANAGEMENT_SUBNET, "via", WORKSTATION_GATEWAY)


DEBUG_PORT = 0xE9
BIOS_BYTES = 64 * 1024
RESET_VECTOR = BIOS_BYTES - 16


def firmware(marker):
    # Execute entirely within the reset segment. No stack, disk
    # access, interrupts or guest-supplied code.
    code = bytearray(b"\xfa")  # CLI
    for value in marker.encode("ascii") + b"\n":
        code.extend((0xB0, value, 0xE6, DEBUG_PORT))  # MOV, OUT
    code.extend(b"\xf4\xeb\xfd")  # HLT, jump back to HLT

    image = bytearray(BIOS_BYTES)
    start = RESET_VECTOR - len(code)
    image[start:RESET_VECTOR] = code
    # Relative jump from the end of the three-byte instruction.
    jump = struct.Struct("<Bh")
    offset = start - (RESET_VECTOR + jump.size)
    jump.pack_into(image, RESET_VECTOR, 0xE9, offset)
    return image


def sealed_firmware(stack, marker):
    import fcntl

    flags = os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING
    fd = own(stack, os.memfd_create("smoke", flags))
    if os.write(fd, firmware(marker)) != BIOS_BYTES:
        raise ValueError("Incomplete firmware.")
    seals = (
        fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SHRINK
        | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SEAL
    )
    fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
    return fd


def qemu_arguments(bios_path, serial):
    return [
        "/usr/bin/qemu-system-x86_64",
        "-no-user-config",
        "-nodefaults",
        "-no-reboot",
        "-machine", "pc,accel=kvm",
        "-bios", bios_path,
        "-display", "none",
        "-serial", serial,
        "-monitor", "none",
        "-parallel", "none",
    ]


def network_arguments(taps, addresses=None, cables=None):
    if len(taps) != len(PORTS):
        raise ValueError("Unexpected TAP count.")
    tap_fds = dict(zip(TAP_PORTS, taps))
    roles = TAP_PORTS if addresses is None else addresses
    if not TAP_PORTS.keys() <= roles.keys():
        raise ValueError("Missing CHR TAP role.")

    args = []

    def netdev(backend):
        args.extend(["-netdev", backend])

    for role in roles:
        port = role.split("_")[1]
        tap = role in tap_fds and (not cables or role == WORKSTATION)
        cable = cables and role in cables
        if tap:
            fd = tap_fds[role]
            netdev(f"tap,id=port{port},fd={fd},vhost=off")
        if cable:
            fd = cables[role]
            wire_id = f"wire{port}"
            netdev(f"dgram,id={wire_id},local.type=fd,local.str={fd}")

        device = "e1000"
        if tap and cable:
            # Only OpenTofu needs a TAP alongside the cable.
            hub = f"hubid={port}"
            netdev(f"hubport,id=tap,{hub},netdev=port{port}")
            netdev(f"hubport,id=cable,{hub},netdev={wire_id}")
            netdev(f"hubport,id=hub,{hub}")
            device += ",netdev=hub"
        elif cable:
            device += f",netdev={wire_id}"
        elif tap:
            device += f",netdev=port{port}"
        if addresses is not None:
            device += f",mac={addresses[role]}"
        args.extend(["-device", f"{device},romfile=,rombar=0"])
    return args


def guest_arguments(bios, taps):
    args = qemu_arguments(f"/proc/self/fd/{bios}", "none")
    args.extend([
        "-chardev", "stdio,id=marker,signal=off",
        "-device",
        f"isa-debugcon,chardev=marker,iobase={DEBUG_PORT:#x}",
    ])
    return args + network_arguments(taps)


def chr_arguments(taps, addresses=None, cables=None):
    args = qemu_arguments(CHR_BIOS, "stdio")
    args.extend([
        "-m", str(CHR_MEMORY_MIB),
        "-drive", f"format=raw,if=ide,file={CHR_DISK}",
    ])
    return args + network_arguments(taps, addresses, cables)


def check_marker(actual, marker, status):
    expected = marker.encode("ascii") + b"\n"
    if actual != expected or status is not None:
        raise ValueError("Missing live guest marker.")


def wait_for_shutdown(guest, marker):
    # The independent supervisor bounds both protocol waits.
    output = guest.stdout
    actual = output.readline(len(marker) + 2)
    pending, _, _ = select.select([output], [], [], 0)
    if pending:
        raise ValueError("Unexpected guest output or exit.")
    check_marker(actual, marker, guest.poll())
    print("ready", flush=True)

    readable, _, _ = select.select([output, sys.stdin], [], [])
    if output in readable or guest.poll() is not None:
        raise ValueError("Unexpected guest output or exit.")
    if sys.stdin.buffer.read(1):
        raise ValueError("Expected control pipe closure.")


# The fresh console prompt ends in a space, without a newline.
CHR_PROMPT = b"MikroTik 7.24.8 (long-term)\r\r\nCHR Login: "
# CHR resets the terminal (ESC c) just before the banner.
CHR_PROMPTS = (b"\n" + CHR_PROMPT, b"\x1bc" + CHR_PROMPT)
PROMPT_BYTES = max(len(prompt) for prompt in CHR_PROMPTS)
SERIAL_READ_BYTES = 4096
SERIAL_LIMIT_BYTES = 64 * 1024


def chr_activity(guest, timeout):
    readable, _, _ = select.select(
        [sys.stdin, guest.stdout], [], [], timeout
    )
    if sys.stdin in readable:
        if sys.stdin.buffer.read(1):
            raise ValueError("Expected control pipe closure.")
        return None
    if guest.poll() is not None:
        raise ValueError("CHR exited before shutdown.")
    return readable


def wait_for_chr(
    guest, marker=None, addresses=None, goal="ready", wires=None,
):
    serial = guest.stdout
    remaining_bytes = SERIAL_LIMIT_BYTES
    # Treat the start of the stream as the start of a line.
    tail = b"\n"
    pending_event = None

    while True:
        # Drain queued bytes and check for cancellation before
        # accepting a prompt that could end at a read boundary.
        prompt = tail is not None and tail.endswith(CHR_PROMPTS)
        timeout = 0 if prompt or pending_event else None
        readable = chr_activity(guest, timeout)
        if readable is None:
            return

        if serial in readable:
            chunk = serial.read(SERIAL_READ_BYTES)
            if not chunk:
                raise ValueError("CHR serial output closed.")
            remaining_bytes -= len(chunk)
            if remaining_bytes < 0:
                raise ValueError("CHR serial output limit exceeded.")
            if tail is not None:
                tail = (tail + chunk)[-PROMPT_BYTES:]
            continue

        if pending_event:
            prefix = "traffic differs:"
            line = ascii(pending_event)[1:-1]
            if len(line) > MAX_LINE and line.startswith(prefix):
                end = line.rfind(")", 0, MAX_LINE - len(" ..."))
                line = (line[:end + 1] or prefix) + " ..."
            print(line, flush=True)
            if pending_event != goal:
                return
            pending_event = None
            continue

        if not prompt:
            continue

        tail = None
        if goal == "ready":
            print("ready", flush=True)
            continue

        from tools.lab.adapters import chr_console

        # Recheck control and guest liveness before either event.
        # Keep success and refusal pending until we drain the console
        # again. EOF or excess output must still prevent confirmation.
        outcome = chr_console.verify(
            guest, marker, addresses, goal, remaining_bytes, wires
        )
        if outcome is None:
            return
        pending_event, remaining_bytes = outcome


def stop(guest):
    guest.stdout.close()
    status = guest.poll()
    if status is not None:
        raise ValueError(f"Guest exited before shutdown ({status}).")

    guest.terminate()
    try:
        status = guest.wait(timeout=CHILD_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        guest.kill()
        guest.wait(timeout=CHILD_TIMEOUT_SECONDS)
        raise ValueError("Guest required forced shutdown.")

    if status not in (0, -signal.SIGTERM):
        raise ValueError(f"Unexpected guest exit status {status}.")


def boot(stack, marker, taps, mode):
    addresses = None
    guest_input = subprocess.DEVNULL
    if mode in CONSOLE_GOALS:
        if sys.flags.isolated:
            sys.path.insert(0, "/")
        from tools.lab.models import chr_interfaces

        addresses = chr_interfaces.addresses(marker)
        guest_input = subprocess.PIPE

    wires = None
    if mode == "applied":
        from tools.lab.models import access

        wires, cables = {}, {}
        for role in access.PORTS:
            local, remote = socket.socketpair(
                socket.AF_UNIX, socket.SOCK_DGRAM
            )
            wires[role] = stack.enter_context(local)
            cables[role] = stack.enter_context(remote).fileno()

        args = chr_arguments(taps, addresses, cables)
        workstation = dict(zip(TAP_PORTS, taps))[WORKSTATION]
        descriptors = (workstation, *cables.values())
    elif mode is not None:
        args = chr_arguments(taps, addresses)
        descriptors = tuple(taps)
    else:
        bios = sealed_firmware(stack, marker)
        args = guest_arguments(bios, taps)
        descriptors = (bios, *taps)

    if not authorised("verified", b"boot\n"):
        return
    guest = subprocess.Popen(
        args,
        env={},
        close_fds=True,
        pass_fds=descriptors,
        stdin=guest_input,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )
    stack.callback(stop, guest)
    if mode in CONSOLE_GOALS:
        stack.callback(guest.stdin.close)
        wait_for_chr(guest, marker, addresses, mode, wires)
    elif mode == "chr":
        wait_for_chr(guest)
    else:
        wait_for_shutdown(guest, marker)


def run(marker, fault, mode=None):
    validate(marker, fault, mode)
    check_sandbox()
    try:
        with ExitStack() as stack:
            taps = wire(stack, fault, mode)
            if taps is not None:
                drop_privileges()
                boot(stack, marker, taps, mode)
    except Refused as refusal:
        if str(refusal) != fault:
            raise ValueError("Unrequested wiring fault.")
        check_pipes()
        print(f"refused {fault}", flush=True)
        return 1

    check_pipes()
    print("closed", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run(*sys.argv[1:]))
    except Exception as error:
        # Never echo command arguments, process output or paths.
        reason = type(error).__name__
        if type(error) is ValueError:
            reason = str(error)
        elif isinstance(error, OSError):
            reason += f" (errno {error.errno})"
        print(f"Lab sandbox failed. {reason}", file=sys.stderr)
        sys.exit(1)
