from contextlib import ExitStack
from copy import deepcopy

from adapters.files import encrypted_document, flatten, load, parse_template, read
from adapters.sops import decrypt, encrypt
from adapters.writes import locked, prepare, publish, remove_entry, update_entry
from models.entries import (
    HIDDEN, SecretError, check_groups, put, random_password, remove, single_line,
    states, validate_name, validate_template,
)


class ReloadRequired(SecretError):
    """Discard the snapshot and show both files as they are now."""


def writable(file):
    if file.read_only:
        raise SecretError("backup/restic is read-only. Use ./bin/backup rotate.")


def unchanged(file):
    current = read(file.template_path, file.root), read(file.encrypted_path, file.root)
    if current != file.originals:
        raise ReloadRequired(f"{file.name} changed on disk. Loaded again. Your change wasn't saved.")


def save(file, *, template=None, change_values=None):
    writable(file)
    original_template, original_encrypted = file.originals
    try:
        with locked(file.root), ExitStack() as copies:
            unchanged(file)
            if change_values:
                values = decrypt(file, original_encrypted)
                change_values(values)
                encrypted = encrypt(file, values)
                stored = flatten(encrypted_document(encrypted))
                expected_states = {
                    key: "empty" if value == "" else HIDDEN
                    for key, value in flatten(values).items()
                }
                if states([], stored) != expected_states:
                    raise SecretError("SOPS did not encrypt every value.")
                encrypted_copy = copies.enter_context(prepare(file.encrypted_path, encrypted))
                if decrypt(file, encrypted_copy.read_bytes()) != values:
                    raise SecretError("Encrypted values did not survive verification.")

            if template is not None:
                validate_template(template)
                template_copy = copies.enter_context(prepare(file.template_path, template))
                if parse_template(template_copy.read_bytes()) != template:
                    raise SecretError("Template did not survive verification.")

            unchanged(file)
            if change_values:
                publish(encrypted_copy, file.encrypted_path, original_encrypted)
            if template is not None:
                try:
                    publish(template_copy, file.template_path, original_template)
                except OSError:
                    if change_values:
                        raise ReloadRequired(
                            f"{file.name} · Values saved. Template unchanged. Loaded again."
                        ) from None
                    raise
    except OSError:
        raise SecretError(f"{file.name} · Save failed. Check disk space and permissions.") from None


def create(root, name):
    file = load(root, name)
    if file.originals != (None, None):
        raise SecretError(f"{name} already exists.")
    save(file, template=file.template)


def show(file, name):
    unchanged(file)
    if file.states[name] == "missing":
        return ""
    values = flatten(decrypt(file, file.originals[1]))
    return single_line(values.get(name, ""))


def check_target(file, name):
    writable(file)
    validate_name(name)
    if name in file.groups:
        raise SecretError(f"{name} is already a group.")
    check_groups(set(file.states) | {name})


def set_value(file, name, value):
    check_target(file, name)
    single_line(value)

    def change(values):
        single_line(flatten(values).get(name, ""))
        put(values, name, value)

    save(file, change_values=change)


def set_random(file, name):
    writable(file)
    length = file.entries.get(name, {}).get("random_length", 20)
    set_value(file, name, random_password(length))


def edit_entry(file, name, fields, previous=None):
    check_target(file, name)
    if name != previous and name in file.states:
        raise SecretError(f"{name} is already taken.")
    template = deepcopy(file.template)
    update_entry(template["secrets"], name, fields, previous)
    validate_template(template)

    def rename(values):
        put(values, name, remove(values, previous))

    move = previous != name and file.states.get(previous, "missing") != "missing"
    save(file, template=template, change_values=rename if move else None)


def delete_entry(file, name):
    writable(file)
    template = deepcopy(file.template)
    remove_entry(template["secrets"], name, file.originals[0])

    def delete(values):
        remove(values, name)

    has_value = file.states[name] != "missing"
    save(file, template=template, change_values=delete if has_value else None)
