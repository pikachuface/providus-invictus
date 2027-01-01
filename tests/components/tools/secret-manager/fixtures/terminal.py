import os
import pty
import select
import subprocess
import termios
import time
from contextlib import contextmanager


@contextmanager
def terminal(command, **options):
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (24, 80))
    try:
        process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, **options)
    finally:
        os.close(slave)
    try:
        yield process, master
        process.wait(timeout=5)
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait()


def read_until(master, marker=None):
    output = bytearray()
    deadline = time.monotonic() + 10
    while not marker or marker not in output:
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError("No terminal response")
        try:
            block = os.read(master, 8192)
        except OSError:
            break
        if not block:
            break
        output.extend(block)
    if marker and marker not in output:
        raise AssertionError("Terminal closed before the expected prompt")
    return bytes(output)
