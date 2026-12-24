"""Validate the configured Linux mount before using guest disks."""

import os
import re
import stat
from pathlib import Path

from discovery.inputs import check_run_id

MOUNTS = Path("/proc/self/mountinfo")
PRIVATE = 0o700
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def visible_mount_id(root: Path) -> str:
    """An ancestor can hide a mount still listed in mountinfo."""
    descriptor = os.open(root, DIRECTORY)
    try:
        info = Path(f"/proc/self/fdinfo/{descriptor}").read_text()
    finally:
        os.close(descriptor)

    match = re.search(r"^mnt_id:[ \t]+([0-9]+)$", info, re.MULTILINE)
    if not match:
        raise OSError(f"Missing visible mount ID for {root}")
    return match[1]


def check_mount(root: Path):
    """Require one explicit mount, including same-device binds."""
    if not root.is_absolute() or ".." in root.parts or not root.name:
        raise OSError(f"Expected an absolute guest mount at {root}")
    for path in (*reversed(root.parents), root):
        if not stat.S_ISDIR(path.lstat().st_mode):
            raise OSError(f"Unsafe guest storage path at {path}")

    # mountinfo escapes whitespace and backslashes as octal digits.
    def decode(match):
        return chr(int(match[1], 8))

    mounts = []
    with MOUNTS.open(errors="surrogateescape") as stream:
        for line in stream:
            fields = line.split(" ", 5)
            if len(fields) < 6:
                raise OSError(f"Invalid mount entry in {MOUNTS}")
            point = Path(re.sub(r"\\([0-7]{3})", decode, fields[4]))
            if point == root:
                mounts.append(fields[0])
            elif point.is_relative_to(root):
                raise OSError(f"Nested guest mount at {point}")
    if len(mounts) != 1:
        raise OSError(f"Expected one guest storage mount at {root}")
    if visible_mount_id(root) != mounts[0]:
        raise OSError(f"Guest storage mount hidden at {root}")

    runs = root / "runs"
    try:
        info = runs.lstat()
    except FileNotFoundError:
        return mounts[0]
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o022
    ):
        raise OSError(f"Unsafe guest storage directory at {runs}")
    return mounts[0]


class GuestStorage:
    """Keep a fresh directory pinned until the worker exits."""

    def __init__(self, root, run_id):
        check_run_id(run_id)
        self.root = root
        self.path = root / "runs" / run_id
        self.created = False
        self.descriptor = None

    def prepare(self):
        if not self.created:
            self.mount = check_mount(self.root)
            self.path.parent.mkdir(mode=PRIVATE, exist_ok=True)
            self.check_mount()
            self.path.mkdir(mode=PRIVATE)
            self.created = True
            self.descriptor = os.open(self.path, DIRECTORY)

            # Only a new directory can inherit setgid from runs/.
            if os.fstat(self.descriptor).st_mode & stat.S_ISGID:
                self.check_directory(mode=PRIVATE | stat.S_ISGID)
                os.fchmod(self.descriptor, PRIVATE)

        self.check_directory()
        return self.path

    def check_mount(self):
        if check_mount(self.root) != self.mount:
            raise OSError(f"Guest mount changed at {self.root}")

    def check_directory(self, *, mode=PRIVATE):
        self.check_mount()
        info = self.path.lstat()
        if (
            self.descriptor is None
            or not os.path.samestat(info, os.fstat(self.descriptor))
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != mode
        ):
            raise OSError(f"Unsafe guest directory at {self.path}")

    def cleanup(self):
        self.check_directory()
        # Reject the entire set before removing anything. No links,
        # subdirectories, special files or other users' files.
        files = os.listdir(self.descriptor)
        for name in files:
            info = os.stat(
                name, dir_fd=self.descriptor, follow_symlinks=False
            )
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.geteuid()
            ):
                path = self.path / name
                raise OSError(f"Unsafe guest disk at {path}")

        self.check_directory()
        for name in files:
            os.unlink(name, dir_fd=self.descriptor)
        self.path.rmdir()
        self.close()

    def close(self):
        if self.descriptor is not None:
            os.close(self.descriptor)
            self.descriptor = None
