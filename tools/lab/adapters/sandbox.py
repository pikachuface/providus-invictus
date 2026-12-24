"""Build the single supported workstation sandbox."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from . import worker


RUNTIME = Path("/usr/lib64")
CHR_BIOS_SOURCE = "/usr/share/qemu/bios-256k.bin"


def runtime_file(name):
    """Keep the original loader name but mount its checked target."""
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError("Invalid runtime library path.")
    target = (RUNTIME / name).resolve()
    if not target.is_relative_to(RUNTIME) or not target.is_file():
        raise ValueError(f"Expected a runtime file under {RUNTIME}.")
    return target


def command(
    marker: str, fault: str = "", *,
    disk_fd: int | None = None, console: str = "",
) -> list[str]:
    mode = None if disk_fd is None else "chr"
    if type(console) is not str:
        raise ValueError("Expected a console goal.")
    if console:
        if disk_fd is None or console not in worker.CONSOLE_GOALS:
            raise ValueError("Expected a CHR disk and console goal.")
        mode = console
    worker.validate(marker, fault, mode)
    if not os.getuid() or not os.geteuid():
        raise PermissionError("The lab requires an ordinary user.")

    if disk_fd is not None:
        if (
            type(disk_fd) is not int
            or disk_fd <= max(worker.STANDARD_FDS)
        ):
            raise ValueError("Expected a private disk descriptor.")
        if not stat.S_ISREG(os.fstat(disk_fd).st_mode):
            raise ValueError("Expected a regular disk file.")

    argv = [
        "/usr/bin/bwrap",
        "--unshare-all",
        "--unshare-user",
        "--die-with-parent",
        "--as-pid-1",
        "--new-session",
        "--clearenv",
        "--hostname", worker.HOSTNAME,
        "--chdir", "/",
        "--cap-drop", "ALL",
        "--cap-add", "CAP_NET_ADMIN",
        "--cap-add", "CAP_SYS_ADMIN",
        "--proc", "/proc",
        "--symlink", "usr/lib64", "/lib64",
    ]
    for device in ("/dev/null", "/dev/kvm", "/dev/net/tun"):
        argv.extend(["--dev-bind", device, device])

    # Pin this workstation's runtime. Missing libraries must stop
    # startup instead of exposing the whole library tree.
    # After upgrades, review non-frozen module paths from Python
    # -ISB with the worker imports, including fcntl and codecs.
    # Include os.py for Python prefix discovery. Follow readelf -d
    # NEEDED names recursively from the extensions and three tools.
    # Keep loader names in runtime.txt and repeat the opt-in checks.
    here = Path(__file__).parent
    libraries = (here / "runtime.txt").read_text().splitlines()
    if not libraries:
        raise ValueError("Empty runtime manifest.")
    for name in libraries:
        source = runtime_file(name)
        argv.extend(["--ro-bind", str(source), str(RUNTIME / name)])

    for tool in ("python3", "ip", "qemu-system-x86_64"):
        path = f"/usr/bin/{tool}"
        argv.extend(["--ro-bind", path, path])

    argv.extend([
        "--ro-bind", str(here / "worker.py"), "/worker.py",
    ])
    if disk_fd is not None:
        argv.extend([
            "--ro-bind", CHR_BIOS_SOURCE, worker.CHR_BIOS,
            "--bind-fd", str(disk_fd), worker.CHR_DISK,
        ])
    if console:
        for path in (
            "models/chr_interfaces.py",
            "adapters/chr_console.py",
        ):
            argv.extend([
                "--ro-bind", str(here.parent / path),
                f"/tools/lab/{path}",
            ])

    argv.extend([
        "--remount-ro", "/",
        "--",
        "/usr/bin/python3",
        "-ISB",
        "/worker.py",
        marker,
        fault,
    ])
    if mode is not None:
        argv.append(mode)
    return argv
