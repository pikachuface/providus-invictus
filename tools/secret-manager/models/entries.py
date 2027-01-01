import re
import secrets
import string


class SecretError(Exception):
    """A message safe to display, even when the underlying error contains a value."""


ENCRYPTED = "••••••"
SOPS_VALUE = re.compile(
    r"ENC\[[^,\]\s]+,data:[A-Za-z0-9+/=]+,iv:[A-Za-z0-9+/=]+,tag:[A-Za-z0-9+/=]+,type:\w+\]"
)


def validate_name(name):
    if name == "":
        raise SecretError("Enter a name, such as API_TOKEN.")
    if not isinstance(name, str) or name.count(".") > 1:
        raise SecretError("Expected NAME or GROUP.NAME.")
    for part in name.split("."):
        if not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", part):
            raise SecretError(f"{name} · Use letters, digits and _. Start with a letter or _.")
        if part == "sops" or part.endswith("_unencrypted"):
            raise SecretError(f"{name} is reserved by SOPS.")


def check_groups(names):
    for name in names:
        group, dot, _ = name.partition(".")
        if dot and group in names:
            raise SecretError(f"{group} cannot be both a group and a value.")


def validate_template(template):
    if not isinstance(template, dict) or not isinstance(template.get("secrets"), dict):
        raise SecretError("Expected a mapping called secrets.")
    for field in template:
        if field not in ("description", "secrets"):
            raise SecretError(f"Unknown template field {field}.")
    if not isinstance(template.get("description", ""), str):
        raise SecretError("File description must be text.")

    for name, fields in template["secrets"].items():
        validate_name(name)
        if not isinstance(fields, dict):
            raise SecretError(f"{name} needs a description.")
        for field in fields:
            if field not in ("description", "details", "random_length"):
                raise SecretError(f"{name} has unknown field {field}.")
        description = fields.get("description")
        if not isinstance(description, str) or not description.strip():
            raise SecretError(f"{name} needs a description.")
        if not isinstance(fields.get("details", ""), str):
            raise SecretError(f"{name} details must be text.")
        if "random_length" in fields:
            length = fields["random_length"]
            if isinstance(length, bool) or not isinstance(length, int) or length < 1:
                raise SecretError(f"{name} random_length must be a positive integer.")
    check_groups(template["secrets"])


def states(names, stored):
    result = {}
    for name in dict.fromkeys([*names, *stored]):
        value = stored.get(name)
        if name not in stored:
            result[name] = "missing"
        elif value == "":
            result[name] = "empty"
        elif isinstance(value, str) and SOPS_VALUE.fullmatch(value):
            result[name] = ENCRYPTED
        else:
            result[name] = "not encrypted"
    return result


def random_password(length):
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(length))


def require_single_line(value):
    if not isinstance(value, str) or "\0" in value or value.splitlines() not in ([], [value]):
        raise SecretError("Only one line of text can be shown or edited here. Use sops edit.")
    return value


def put(values, name, value):
    group, dot, field = name.partition(".")
    if dot:
        values.setdefault(group, {})[field] = value
    else:
        values[name] = value


def remove(values, name):
    group, dot, field = name.partition(".")
    if not dot:
        return values.pop(name)
    value = values[group].pop(field)
    if not values[group]:
        del values[group]
    return value
