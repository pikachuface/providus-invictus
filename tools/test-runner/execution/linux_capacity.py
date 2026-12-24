import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from execution import guest_storage

# Leave room for other host activity between readings. This margin
# cannot prevent another process from consuming the remaining RAM.
HOST_HEADROOM_MIB = 256

# Allow a small report to be staged and published while scratch
# work still exists. Larger reports can still exhaust either disk.
STAGING_MIB = 1
RESULTS_MIB = 1

# The overview needs a temporary directory and a file. History
# needs two directories plus the lock, metadata and Markdown.
OVERVIEW_INODES = 2
HISTORY_INODES = 5


class CapacityError(Exception):
    """The runner could not establish a safe capacity estimate."""


@dataclass(frozen=True)
class Capacity:
    memory_mib: int
    storage_mib: int
    results_mib: int
    staging_mib: int = STAGING_MIB
    inode_shortages: tuple[str, ...] = ()
    guest_disk_mib: int = 0
    guest_shares_scratch: bool = False


@dataclass(frozen=True)
class _Disk:
    device: int
    free_mib: int
    free_inodes: Optional[int]
    required_inodes: int
    read_only: bool

    def writable_mib(self, free_mib):
        # A read-only bind can share blocks with a writable path.
        return 0 if self.read_only else free_mib


MIB = 1024 * 1024
MEMINFO = Path("/proc/meminfo")
MEMBERSHIP = Path("/proc/self/cgroup")
MOUNTS = Path("/proc/self/mountinfo")


def _host_bytes():
    for line in MEMINFO.read_text().splitlines():
        match = re.fullmatch(r"MemAvailable:\s+([0-9]+)\s+kB", line)
        if match:
            return int(match[1]) * 1024
    raise CapacityError(f"Expected MemAvailable in kB in {MEMINFO}.")


def _membership():
    unified = None
    entries = MEMBERSHIP.read_text().splitlines()
    if not entries:
        raise CapacityError(f"No cgroup entries in {MEMBERSHIP}.")

    for line in entries:
        fields = line.split(":", 2)
        if len(fields) != 3 or not fields[0].isdigit():
            raise CapacityError(f"Invalid entry in {MEMBERSHIP}")
        hierarchy, controllers, group = fields
        path = Path(group)
        if not path.is_absolute() or ".." in path.parts:
            raise CapacityError(f"Unmapped cgroup in {MEMBERSHIP}")
        if "memory" in controllers.split(","):
            return "cgroup", path
        if hierarchy == "0" and not controllers:
            unified = "cgroup2", path
    return unified


def _mount_path(value):
    # mountinfo escapes whitespace and backslashes as octal digits.
    def decode(match):
        return chr(int(match[1], 8))

    return Path(re.sub(r"\\([0-7]{3})", decode, value))


def _mount(kind, group):
    # A bind mount may expose only the leaf. Prefer the mount
    # showing the most ancestors, each of which can limit the job.
    candidates = []
    mount_points = []
    for line in MOUNTS.read_text().splitlines():
        mount, _, details = line.partition(" - ")
        fields = mount.split()
        info = details.split()
        if len(fields) < 5:
            continue
        directory = _mount_path(fields[4])
        mount_points.append(directory)
        if len(info) < 3 or info[0] != kind:
            continue
        if kind == "cgroup" and "memory" not in info[2].split(","):
            continue

        root = _mount_path(fields[3])
        if group.is_relative_to(root) and directory.is_absolute():
            relative = group.relative_to(root)
            candidates.append((len(root.parts), directory, relative))

    if not candidates:
        raise CapacityError(f"Cannot locate {kind} in {MOUNTS}.")
    _, directory, relative = min(candidates)
    leaf = directory / relative
    # Another mount can hide a limit even when the path exists.
    # Exclude only the selected mount. A second entry at the same
    # path makes the visible hierarchy ambiguous.
    mount_points.remove(directory)
    for point in mount_points:
        if not point.is_relative_to(directory):
            continue
        if leaf.is_relative_to(point):
            raise CapacityError(f"Found a masked cgroup at {point}")
    return directory, leaf


def _counter(path, *, optional=False, unlimited=False):
    try:
        value = path.read_text().strip()
    except FileNotFoundError:
        if optional:
            return None
        raise CapacityError(f"Missing counter {path}.") from None

    if unlimited and value == "max":
        return None
    if not value.isascii() or not value.isdecimal():
        raise CapacityError(f"Invalid byte count in {path}.")
    return int(value)


def _remaining(group, kind):
    if kind == "cgroup":
        limit = _counter(group / "memory.limit_in_bytes")
        usage = _counter(group / "memory.usage_in_bytes")
        yield limit - usage

        combined = _counter(
            group / "memory.memsw.limit_in_bytes", optional=True
        )
        if combined is not None:
            usage = _counter(group / "memory.memsw.usage_in_bytes")
            yield combined - usage
        return

    # A parent can enforce memory limits without delegating the
    # controller to its children. The root can lack both files.
    group.stat()
    # Treat the throttling threshold as an admission ceiling too.
    limits = []
    for name in ("memory.max", "memory.high"):
        limit = _counter(group / name, optional=True, unlimited=True)
        if limit is not None:
            limits.append(limit)
    if limits:
        yield min(limits) - _counter(group / "memory.current")


def _memory_mib():
    available = _host_bytes() - HOST_HEADROOM_MIB * MIB
    membership = _membership()
    if membership:
        kind, path = membership
        root, group = _mount(kind, path)
        while True:
            for remaining in _remaining(group, kind):
                available = min(available, remaining)
            if group == root:
                break
            group = group.parent

    return max(0, available // MIB)


def _filesystem(directory, required_inodes, *, must_exist=False):
    # History may not exist yet. Probe the directory that would
    # hold it without creating anything during preflight.
    path = Path(directory)
    while True:
        try:
            details = path.stat()
            break
        except FileNotFoundError:
            if must_exist or path == path.parent:
                raise
            required_inodes += 1
            path = path.parent

    if not stat.S_ISDIR(details.st_mode):
        raise CapacityError(f"Expected a directory at {path}.")
    disk = os.statvfs(path)
    if disk.f_frsize <= 0:
        raise CapacityError(f"Unknown block size for {path}.")
    free_inodes = disk.f_favail if disk.f_files else None
    free = max(0, disk.f_bavail) * disk.f_frsize
    if free_inodes == 0:
        free = 0
    return _Disk(
        details.st_dev, free // MIB, free_inodes, required_inodes,
        read_only=bool(disk.f_flag & os.ST_RDONLY),
    )


def _inode_shortages(staging, history, free_inodes):
    if staging.device == history.device:
        # Reserve both sets without counting on cleanup between
        # publications. Either reading may have seen fewer inodes.
        required = staging.required_inodes + history.required_inodes
        free = free_inodes.get(staging.device)
        if free is not None and free < required:
            yield (
                f"Shared report disk required {required} inodes, "
                f"available {free}."
            )
        return

    for name, disk in (("Overview", staging), ("History", history)):
        free = free_inodes.get(disk.device)
        required = disk.required_inodes
        if free is not None and free < required:
            yield (
                f"{name} disk required {required} inodes, "
                f"available {free}."
            )


def probe(scratch, results, *, guest_root=None) -> Capacity:
    """Measure scratch work, report staging and final publication.

    Pass the actual scratch and history directories. Staging uses
    the scratch filesystem. The storage budget excludes both
    report copies when those directories share a device.
    A guest mount on the scratch device shares that budget.
    """
    try:
        memory = _memory_mib()
        staging = _filesystem(scratch, OVERVIEW_INODES)
        history = _filesystem(results, HISTORY_INODES)
        guest = None
        if guest_root is not None:
            guest_storage.check_mount(guest_root)
            guest = _filesystem(guest_root, 0, must_exist=True)
    except (OSError, ValueError) as error:
        raise CapacityError(str(error)) from error

    # Bind mounts can expose the same free blocks at several paths.
    # Use the tightest reading, then reserve each report once.
    available = {}
    free_inodes = {}
    for disk in (staging, history, guest):
        if disk is None:
            continue
        previous = available.get(disk.device, disk.free_mib)
        available[disk.device] = min(previous, disk.free_mib)
        if disk.free_inodes is not None:
            previous = free_inodes.get(disk.device, disk.free_inodes)
            free_inodes[disk.device] = min(previous, disk.free_inodes)

    staging_free = available[staging.device]
    available[staging.device] = max(0, staging_free - STAGING_MIB)
    results_free = available[history.device]
    available[history.device] = max(0, results_free - RESULTS_MIB)
    guest_free = 0
    if guest is not None:
        guest_free = guest.writable_mib(available[guest.device])

    return Capacity(
        memory_mib=memory,
        storage_mib=staging.writable_mib(available[staging.device]),
        results_mib=history.writable_mib(results_free),
        staging_mib=staging.writable_mib(staging_free),
        inode_shortages=tuple(
            _inode_shortages(staging, history, free_inodes)
        ),
        guest_disk_mib=guest_free,
        guest_shares_scratch=(
            guest is not None and guest.device == staging.device
        ),
    )
