import re
import stat
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.constructor import DuplicateKeyError
from ruamel.yaml.nodes import MappingNode

from models.entries import HIDDEN, SecretError, states, validate_template


@dataclass
class SecretFile:
    root: Path
    name: str
    template_path: Path
    encrypted_path: Path
    originals: tuple[bytes | None, bytes | None]
    template: dict
    states: dict[str, str]
    groups: set[str]

    @property
    def entries(self):
        return self.template["secrets"]

    @property
    def read_only(self):
        return self.name == "backup/restic"

    @property
    def ready(self):
        return bool(self.entries) and all(self.states[key] == HIDDEN for key in self.entries)


def infrastructure(root):
    directory = root / "secrets/infrastructure"
    if directory.parent.is_symlink() or directory.is_symlink():
        raise SecretError("Links in secrets/infrastructure are not allowed.")
    return directory


def discover(root):
    directory = infrastructure(root)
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
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SecretError("Expected a regular file without links.")
    return path.read_bytes()


def duplicate_field(node, position, depth=0):
    if isinstance(node, MappingNode) and depth <= 2:
        for key, value in node.value:
            if key.start_mark.index == position:
                return key.value
            field = duplicate_field(value, position, depth + 1)
            if field:
                return f"{key.value}.{field}"


def parse_template(data):
    try:
        template = YAML().load(data)
    except DuplicateKeyError as error:
        field = duplicate_field(YAML().compose(data), error.problem_mark.index)
        raise SecretError(f"Duplicate template field {field}.") from None
    except (YAMLError, ValueError, TypeError):
        raise SecretError("Invalid template YAML.") from None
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
        raise SecretError("Use a relative file name such as network/wifi.")
    path = infrastructure(root) / name
    template_path = path.parent / ".templates" / f"{path.name}.yaml"
    encrypted_path = path.parent / f"{path.name}.enc.yaml"
    try:
        template = read(template_path, root)
        encrypted = read(encrypted_path, root)
        description = parse_template(template) if template is not None else {"secrets": {}}
        document = encrypted_document(encrypted) if encrypted is not None else {}
        groups = {key for key, value in document.items() if isinstance(value, dict)}
        status = states(description["secrets"], flatten(document))
        return SecretFile(
            root, name, template_path, encrypted_path, (template, encrypted),
            description, status, groups,
        )
    except SecretError as error:
        raise SecretError(f"{name} · {error}") from None
    except OSError:
        raise SecretError(f"{name} could not be read.") from None
