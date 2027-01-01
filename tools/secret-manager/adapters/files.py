import re
import stat
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.constructor import DuplicateKeyError
from ruamel.yaml.nodes import MappingNode

from models.entries import ENCRYPTED, SecretError, states, validate_template


@dataclass
class SecretFile:
    root: Path
    name: str
    template_path: Path
    encrypted_path: Path
    template_bytes: bytes | None
    encrypted_bytes: bytes | None
    template: dict
    states: dict[str, str]
    groups: set[str]

    @property
    def entries(self):
        return self.template["secrets"]

    @property
    def read_only(self):
        # Only backup rotate checks the new key against OpenTofu state.
        return self.name == "backup/restic"

    @property
    def readable_warning(self):
        for name, state in self.states.items():
            if state == "not encrypted":
                return (
                    f"{self.name} · {name} is readable in the file. Don't commit it. "
                    "If you added that line by hand, remove it, then add it again with t and e. "
                    "Otherwise restore an earlier version of the file. Replace the secret if you pushed it."
                )
        return ""

    @property
    def ready(self):
        if not self.entries or self.readable_warning:
            return False
        return all(self.states[key] == ENCRYPTED for key in self.entries)


def secrets_directory(root):
    directory = root / "secrets/infrastructure"
    if directory.parent.is_symlink() or directory.is_symlink():
        raise SecretError("Links in secrets/infrastructure are not allowed.")
    return directory


def discover(root):
    directory = secrets_directory(root)
    names = set()
    for path in directory.rglob("*.yaml"):
        if path.parent.name == ".templates":
            name = path.parent.parent / path.stem
        elif path.name.endswith(".enc.yaml") and path.name != ".enc.yaml":
            name = path.with_name(path.name.removesuffix(".enc.yaml"))
        else:
            continue
        names.add(str(name.relative_to(directory)))
    return sorted(names)


def read(path, root):
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_symlink():
            raise SecretError("Linked folders are not allowed.")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise SecretError("Expected a regular file. Symbolic links are not allowed.")
    return path.read_bytes()


# ruamel reports a position. Walk the template to identify the entry and field.
def duplicate_field(node, position, depth=0):
    if isinstance(node, MappingNode) and depth <= 2:
        for key, value in node.value:
            if key.start_mark.index == position:
                return key.value
            field = duplicate_field(value, position, depth + 1)
            if field:
                return f"{key.value}.{field}"


def parse_template(data, path):
    try:
        template = YAML().load(data)
    except DuplicateKeyError as error:
        field = duplicate_field(YAML().compose(data), error.problem_mark.index)
        raise SecretError(f"Duplicate template field {field}.") from None
    except (YAMLError, ValueError, TypeError) as error:
        mark = getattr(error, "problem_mark", None)
        line = f" at line {mark.line + 1}" if mark else ""
        raise SecretError(f"Invalid template YAML in {path}{line}.") from None
    validate_template(template)
    return template


def flatten(values):
    if not isinstance(values, dict):
        raise SecretError("Expected a mapping of secret names.")
    result = {}
    for name, value in values.items():
        if not isinstance(name, str) or "." in name:
            raise SecretError("Invalid key in encrypted file.")
        if isinstance(value, dict):
            for field, item in value.items():
                if not isinstance(field, str) or "." in field or isinstance(item, dict):
                    raise SecretError("Expected one level of groups.")
                result[f"{name}.{field}"] = item
        else:
            result[name] = value
    for name, value in result.items():
        if value is None or isinstance(value, list):
            raise SecretError(f"{name} · Lists and null values are not supported. Use sops edit.")
    return result


def encrypted_document(data):
    try:
        document = YAML(typ="safe").load(data)
    except (YAMLError, ValueError, TypeError):
        raise SecretError("Invalid encrypted YAML.") from None
    if not isinstance(document, dict):
        raise SecretError("Invalid encrypted YAML.")
    document.pop("sops", None)
    return document


def load(root, name):
    if not all(re.fullmatch(r"[\w-][\w.-]*", part) for part in name.split("/")):
        raise SecretError("Use letters, digits, - and _, with / between folders, such as network/wifi.")
    path = secrets_directory(root) / name
    template_path = path.parent / ".templates" / f"{path.name}.yaml"
    encrypted_path = path.parent / f"{path.name}.enc.yaml"
    try:
        template_bytes = read(template_path, root)
        encrypted_bytes = read(encrypted_path, root)
        template = {"secrets": {}}
        if template_bytes is not None:
            template = parse_template(template_bytes, template_path.relative_to(root))
        document = encrypted_document(encrypted_bytes) if encrypted_bytes is not None else {}
        groups = {key for key, value in document.items() if isinstance(value, dict)}
        status = states(template["secrets"], flatten(document))
        return SecretFile(
            root, name, template_path, encrypted_path, template_bytes, encrypted_bytes,
            template, status, groups,
        )
    except SecretError as error:
        raise SecretError(f"{name} · {error}") from None
    except OSError:
        raise SecretError(f"{name} could not be read.") from None
