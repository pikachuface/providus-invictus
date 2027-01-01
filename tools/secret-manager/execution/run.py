import errno
import os
import shutil
import signal
import sys

from adapters.files import flatten, load
from adapters.sops import decrypt
from models.entries import SecretError


def replace_process_with(root, name, command):
    file = load(root, name)
    if file.template_bytes is None:
        raise SecretError(f"No template for {name}. Check the name in ./bin/secrets.")
    if not file.entries:
        raise SecretError(f"The template for {name} has no entries yet. Add one with ./bin/secrets.")
    if file.groups or any("." in entry for entry in file.entries):
        raise SecretError(f"{name} contains groups and cannot be passed to a command.")
    extras = file.states.keys() - file.entries.keys()
    for key in sorted(extras):
        print(f"{name} · Not passing {key}. The template does not list it.", file=sys.stderr)

    values = flatten(decrypt(file, file.encrypted_bytes))
    missing = [key for key in file.entries if key not in values or values[key] == ""]
    if missing:
        raise SecretError(
            f"{name} · Missing or empty entries · {', '.join(missing)}. Fill them in with ./bin/secrets."
        )
    environment = os.environ.copy()
    for key in file.entries:
        value = values[key]
        if not isinstance(value, str) or "\0" in value:
            raise SecretError(f"{name} · {key} must contain text without null characters.")
        environment[key] = value

    program = command[0]
    # Let execve report permission errors for a file found on the caller's PATH.
    executable = program
    if "/" not in program:
        executable = shutil.which(program) or shutil.which(program, mode=os.F_OK)
        if not executable:
            raise SecretError(f"Command not found · {program} · {os.strerror(errno.ENOENT)}.")

    # The command should start with the defaults Python changed on startup.
    for signal_name in ("SIGPIPE", "SIGXFZ", "SIGXFSZ"):
        if hasattr(signal, signal_name):
            signal.signal(getattr(signal, signal_name), signal.SIG_DFL)
    try:
        os.execve(executable, command, environment)
    except OSError as error:
        raise SecretError(f"Cannot start {program} · {error.strerror}.") from None
