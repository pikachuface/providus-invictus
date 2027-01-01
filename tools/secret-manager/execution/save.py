import re
from contextlib import ExitStack
from copy import deepcopy

from adapters.files import encrypted_document, flatten, load, parse_template, read
from adapters.sops import decrypt, encrypt
from adapters.writes import locked, prepare, move_into_place, remove_entry, update_entry
from models.entries import (
    SecretError, check_groups, put, random_password, remove, require_single_line,
    validate_name, validate_template,
)


class ReloadRequired(SecretError):
    """Discard the snapshot and show both files as they are now."""


class PartialSave(ReloadRequired):
    """The encrypted file was replaced, but the template was not."""


def require_writable(file):
    if file.read_only:
        raise SecretError("backup/restic is read-only. Use ./bin/backup rotate.")


def require_unchanged(file):
    if (
        read(file.template_path, file.root) != file.template_bytes
        or read(file.encrypted_path, file.root) != file.encrypted_bytes
    ):
        raise ReloadRequired(
            f"{file.name} changed on disk and was loaded again. Nothing was saved. Try again."
        )


def prepare_values(file, change_values, copies):
    # SOPS leaves type tags readable. A JSON round trip can lose comments or change types.
    # Encrypted values and SOPS metadata never contain #, and names with # are unsupported.
    if re.search(rb"#|,type:(?!str\])", file.encrypted_bytes or b""):
        raise SecretError(
            f"{file.name} · This file has a comment or a non-text value that could be lost. "
            "Change it with sops edit."
        )
    values = decrypt(file, file.encrypted_bytes)
    change_values(values)
    # Encrypt the whole file again so the current .sops.yaml applies to every entry.
    encrypted = encrypt(file, values)

    # SOPS can succeed with readable or stale values. Reject plaintext before writing a copy.
    stored = flatten(encrypted_document(encrypted))
    expected = flatten(values)
    if stored.keys() != expected.keys() or any(
        value != "" and stored[name] == value for name, value in expected.items()
    ):
        raise SecretError(f"{file.name} · Incomplete encryption. Nothing was saved. Check .sops.yaml.")

    copy = copies.enter_context(prepare(file.encrypted_path, encrypted))
    if decrypt(file, copy.read_bytes()) != values:
        raise SecretError(f"{file.name} · Values did not match. Nothing was saved. Check .sops.yaml.")
    return copy


def save(file, name, *, template=None, change_values=None, partial_message=None, verb="Saved"):
    require_writable(file)
    changed = []
    try:
        with locked(file.root), ExitStack() as copies:
            require_unchanged(file)
            if change_values:
                encrypted_copy = prepare_values(file, change_values, copies)
            if template is not None:
                template_path = file.template_path.relative_to(file.root)
                template_copy = copies.enter_context(prepare(file.template_path, template))
                if parse_template(template_copy.read_bytes(), template_path) != template:
                    raise SecretError(f"{template_path} · Template did not match. Nothing was saved.")

            # Encryption takes time and other editors do not take our lock.
            require_unchanged(file)
            if change_values:
                move_into_place(encrypted_copy, file.encrypted_path, file.encrypted_bytes)
                changed.append(str(file.encrypted_path.relative_to(file.root)))
            if template is not None:
                try:
                    move_into_place(template_copy, file.template_path, file.template_bytes)
                except OSError:
                    if change_values:
                        raise PartialSave(partial_message) from None
                    raise
                changed.append(str(template_path))
    except OSError:
        raise SecretError(f"{file.name} · Save failed. Check disk space and permissions.") from None
    return f"{verb} {name}. Commit and push {' and '.join(changed)}."


def create(root, name):
    file = load(root, name)
    if file.template_bytes is not None or file.encrypted_bytes is not None:
        raise SecretError(f"{name} already exists.")
    return save(file, name, template=file.template)


def read_value(file, name):
    require_unchanged(file)
    if file.states[name] in ("missing", "empty"):
        return ""
    values = flatten(decrypt(file, file.encrypted_bytes))
    return require_single_line(values.get(name, ""))


def check_target(file, name):
    require_writable(file)
    validate_name(name)
    if name in file.groups:
        raise SecretError(f"{name} is already a group.")
    check_groups(set(file.states) | {name})


def set_value(file, name, value):
    check_target(file, name)
    require_single_line(value)

    def change(values):
        require_single_line(flatten(values).get(name, ""))
        put(values, name, value)

    return save(file, name, change_values=change)


def set_random(file, name):
    length = file.entries.get(name, {}).get("random_length", 20)
    return set_value(file, name, random_password(length))


def save_template_entry(file, name, fields, previous=None):
    check_target(file, name)
    if name != previous and name in file.states:
        raise SecretError(f"{name} is already taken.")
    template = deepcopy(file.template)
    update_entry(template["secrets"], name, fields, previous, file.template_bytes)
    validate_template(template)

    def rename(values):
        put(values, name, remove(values, previous))

    move = previous != name and file.states.get(previous, "missing") != "missing"
    partial_message = f"Value moved to {name}. Press t to describe it."
    if previous in file.entries:
        partial_message += f" To remove the old entry, select {previous}, press t, then Ctrl+D."
    return save(
        file, name, template=template, change_values=rename if move else None,
        partial_message=partial_message,
    )


def delete_entry(file, name):
    template = None
    if name in file.entries:
        template = deepcopy(file.template)
        remove_entry(template["secrets"], name, file.template_bytes)

    def delete(values):
        remove(values, name)

    has_value = file.states[name] != "missing"
    return save(
        file, name, verb="Deleted", template=template, change_values=delete if has_value else None,
        partial_message=f"Value deleted, but {name} is still in the template. Press t, then Ctrl+D again.",
    )
