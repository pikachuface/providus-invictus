"""Open the CHR image and OpenTofu tools for one private boot."""

import hashlib
import os
import re
import secrets
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path


IMAGE = Path("images/router-os/chr-7.24.8.img")
TOFU = Path("open-tofu/tofu")
PROVIDER_ARCHIVE = TOFU.parent / (
    "terraform-provider-routeros_1.99.1_linux_amd64.zip"
)
IMAGE_BYTES = 128 * 1024 * 1024
IMAGE_SHA256 = (
    "8ecc9b23309e1f8c2324b49912bdb0f45911322a778da4b589abda4291b37633"
)
CHUNK_BYTES = 1024 * 1024
RUN_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]*")


def _directory(pins, path, parent=None):
    # O_NOFOLLOW applies only to the last component of each open.
    flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW
    for part in path.parts:
        parent = os.open(part, flags, dir_fd=parent)
        pins.callback(os.close, parent)
    return parent


def _source(pins, root, path):
    folder = _directory(pins, path.parent, root)
    # Inspect the inode without opening a device or waiting on a FIFO.
    flags = os.O_PATH | os.O_NOFOLLOW
    handle = os.open(path.name, flags, dir_fd=folder)
    pins.callback(os.close, handle)
    info = os.fstat(handle)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_mode & 0o222
    ):
        raise ValueError(f"Expected a single read-only file: {path}")
    return pins.enter_context(open(f"/proc/self/fd/{handle}", "rb"))


def _chunks(stream):
    # Bound disk usage even if the image grows during the copy.
    remaining = IMAGE_BYTES
    while remaining:
        chunk = stream.read(min(CHUNK_BYTES, remaining))
        if not chunk:
            raise ValueError(f"Expected {IMAGE_BYTES} CHR bytes")
        remaining -= len(chunk)
        yield chunk


def _copy(source, disk):
    for chunk in _chunks(source):
        disk.write(chunk)


def _digest(disk):
    digest = hashlib.sha256()
    for chunk in _chunks(disk):
        digest.update(chunk)
    return digest.hexdigest()


def _verify(disk):
    disk.seek(0)
    before = os.fstat(disk.fileno())
    if before.st_size != IMAGE_BYTES:
        raise ValueError(f"Expected {IMAGE_BYTES} bytes in CHR copy")
    if _digest(disk) != IMAGE_SHA256:
        raise ValueError(f"CHR copy failed SHA-256 check for {IMAGE}")

    after = os.fstat(disk.fileno())
    if (
        after.st_size != IMAGE_BYTES
        or after.st_ctime_ns != before.st_ctime_ns
        or after.st_nlink != 1
    ):
        raise ValueError("CHR copy changed during verification")
    disk.seek(0)


def _grant(pins, directory, identity):
    if (
        not directory.is_absolute()
        or ".." in directory.parts
        or directory.parent.name != "runs"
        or not directory.parent.parent.name
        or not RUN_ID.fullmatch(directory.name)
    ):
        raise ValueError("Expected a private runs/<run-id> directory")

    root = _directory(pins, directory.parent.parent)
    run = _directory(pins, Path("runs") / directory.name, root)
    info = os.fstat(run)
    if (
        (info.st_dev, info.st_ino) != identity
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o700
    ):
        raise ValueError(f"Unsafe guest directory at {directory}")

    return root, run


def open_tools(pins, directory, identity):
    root, _ = _grant(pins, directory, identity)
    tofu = _source(pins, root, TOFU).fileno()
    if not os.access(f"/proc/self/fd/{tofu}", os.X_OK):
        raise ValueError(f"Expected an executable at {TOFU}")
    return tofu, _source(pins, root, PROVIDER_ARCHIVE).fileno()


@contextmanager
def open_disk(directory: Path, identity: tuple[int, int]):
    """Leave every copy in the granted directory for the scheduler."""
    with ExitStack() as pins:
        root, run = _grant(pins, directory, identity)
        source = _source(pins, root, IMAGE)
        if os.fstat(source.fileno()).st_size != IMAGE_BYTES:
            message = f"Expected {IMAGE_BYTES} bytes in {IMAGE}"
            raise ValueError(message)

        name = f"chr-{secrets.token_hex()}.img"
        flags = os.O_RDWR | os.O_CREAT | os.O_EXCL
        descriptor = os.open(name, flags, 0o600, dir_fd=run)

        with os.fdopen(descriptor, "w+b") as disk:
            _copy(source, disk)
            pins.close()
            _verify(disk)
            yield disk
