"""Build the single supported workstation sandbox."""

import os
from pathlib import Path

from . import worker


RUNTIME = Path("/usr/lib64")


def runtime_file(name):
    """Keep the original loader name but mount its checked target."""
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError("Invalid runtime library path.")
    target = (RUNTIME / name).resolve()
    if not target.is_relative_to(RUNTIME) or not target.is_file():
        raise ValueError(f"Expected a runtime file under {RUNTIME}.")
    return target


def command(marker: str, fault: str = "") -> list[str]:
    worker.validate(marker, fault)
    if not os.getuid() or not os.geteuid():
        raise PermissionError("The lab requires an ordinary user.")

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

    return argv + [
        "--ro-bind", str(here / "worker.py"), "/worker.py",
        "--remount-ro", "/",
        "--",
        "/usr/bin/python3",
        "-ISB",
        "/worker.py",
        marker,
        fault,
    ]
