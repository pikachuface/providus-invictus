import json
import os
import subprocess

from models.entries import SecretError


def sops(file, operation, data, *options):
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
        raise SecretError(
            f"{file.name} · SOPS could not {operation}. Check .sops.yaml and set "
            "SOPS_AGE_KEY_FILE to your age identity file."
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
