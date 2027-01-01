import json
import os
import subprocess

from models.entries import SecretError


def sops(file, operation, data, *options):
    # SOPS_AGE_RECIPIENTS and other overrides could bypass the checkout's .sops.yaml.
    environment = {
        name: value for name, value in os.environ.items()
        if not name.startswith("SOPS_") or name in ("SOPS_AGE_KEY_FILE", "SOPS_AGE_KEY")
    }
    try:
        result = subprocess.run(
            ["sops", "--config", ".sops.yaml", operation, *options], cwd=file.root, env=environment,
            input=data, capture_output=True,
        )
    except FileNotFoundError:
        raise SecretError("Install SOPS with mise install sops and put it on PATH.") from None
    if result.returncode:
        if operation == "encrypt":
            raise SecretError(f"{file.name} · SOPS could not encrypt. Check .sops.yaml.")
        if file.readable_warning:
            raise SecretError(f"SOPS could not decrypt the file. {file.readable_warning}")
        raise SecretError(
            f"{file.name} · SOPS could not decrypt it. Check your age key "
            "(~/.config/sops/age/keys.txt or SOPS_AGE_KEY_FILE). "
            "A hand edit or a merge conflict can also cause this."
        )
    return result.stdout


def decrypt(file, data):
    if data is None:
        return {}
    plaintext = sops(file, "decrypt", data, "--input-type", "yaml", "--output-type", "json")
    try:
        return json.loads(plaintext)
    except ValueError:
        raise SecretError(f"{file.name} · Invalid SOPS output.") from None


def encrypt(file, values):
    return sops(
        file, "encrypt", json.dumps(values).encode(),
        "--filename-override", file.encrypted_path.relative_to(file.root),
        "--input-type", "json", "--output-type", "yaml",
    )
