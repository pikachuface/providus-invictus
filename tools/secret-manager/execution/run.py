import os
import shutil
import signal
import sys

from adapters.files import flatten, load
from adapters.sops import decrypt
from models.entries import SecretError


def run(root, name, command):
    file = load(root, name)
    template, encrypted = file.originals
    if template is None:
        raise SecretError(f"{name} has no template.")
    if file.groups or any("." in entry for entry in file.entries):
        raise SecretError(f"{name} contains groups and cannot be passed to a command.")
    extras = file.states.keys() - file.entries.keys()
    if extras:
        print(f"{name} · Ignoring {', '.join(sorted(extras))}", file=sys.stderr)

    values = flatten(decrypt(file, encrypted))
    missing = [key for key in file.entries if not values.get(key)]
    if missing:
        raise SecretError(f"{name} · Missing or empty entries · {', '.join(missing)}")
    environment = os.environ.copy()
    for key in file.entries:
        value = values[key]
        if not isinstance(value, str) or "\0" in value:
            raise SecretError(f"{name} · {key} must contain text without null characters.")
        environment[key] = value

    executable = shutil.which(command[0])
    if not executable:
        raise SecretError("Command not found on PATH.")
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    os.execve(executable, command, environment)
