"""Validate repository paths before opening or hashing local files."""

import stat
from pathlib import Path

from discovery.paths import is_fixture

# Only these public files may be hidden inputs.
PUBLIC_CONFIG_FILES = (
    ".config/ai-rulez/config.toml",
    ".config/mise.toml",
    ".config/mise.lock",
    (
        "infrastructure/network/sites/home/open-tofu/"
        "router-os/.terraform.lock.hcl"
    ),
)


class PrivateInput(ValueError):
    """Automatic discovery must ignore this private path."""


def check_file(path):
    if path.is_absolute() or ".." in path.parts or is_fixture(path):
        raise ValueError("expected a file in an allowed folder")

    for parent in reversed(path.parents):
        if parent.is_symlink():
            raise ValueError(f"remove symlink {parent}")

    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a regular file without links")


def input_file(name):
    if not isinstance(name, str) or not name.isprintable():
        raise ValueError("expected a file path")
    path = Path(name)
    if not path.parts or str(path) != name or "\\" in name:
        raise ValueError("use a canonical repository-relative path")

    public_config = name in PUBLIC_CONFIG_FILES
    for part in path.parts:
        hidden = part.startswith(".") and not public_config
        if hidden or part.casefold() == "secrets":
            message = "hidden and private paths are excluded"
            raise PrivateInput(message)

    private = {
        "credentials.json",
        "secrets.yaml",
        "secrets.yml",
        "state.lock",
    }
    suffixes = (
        ".key",
        ".pem",
        ".tfplan",
        ".tfvars",
        ".tfvars.json",
    )
    filename = path.name.casefold()
    if (
        path.parts[0] in {"local", "old"}
        or filename in private
        or filename.startswith("tfplan")
        or filename.endswith(suffixes)
        or ".tfstate" in filename
    ):
        raise PrivateInput("private inputs are excluded")

    check_file(path)
    return path
