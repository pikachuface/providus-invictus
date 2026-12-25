import re
from pathlib import Path
from unittest import TestCase


FIRST_RUN = Path(
    "infrastructure/network/sites/home/open-tofu/router-os/first-run"
)


class FirstRunTests(TestCase):
    def test_passwords_are_supplied_only_at_run_time(self):
        script = (FIRST_RUN / "console.rsc").read_text()
        passwords = []
        for line in script.splitlines():
            if line.startswith("#"):
                continue
            if "password=" in line:
                owner = line.split()[0]
                value = line.partition("password=")[2]
                passwords.append((owner, value))

        self.assertTrue(passwords == [
            ("/user/set", "<admin password>"),
            ("/user/add", "<opentofu password>"),
        ], "Expected the two account password placeholders.")

    def test_each_console_object_has_one_matching_import(self):
        fields = {
            "/interface/bridge/add": ("interface_bridge", "name"),
            "/interface/bridge/port/add": (
                "interface_bridge_port", "interface",
            ),
            "/interface/vlan/add": ("interface_vlan", "name"),
            "/ip/address/add": ("ip_address", "address"),
        }
        objects = []
        script = (FIRST_RUN / "console.rsc").read_text()
        script = re.sub(r"^#.*", "", script, flags=re.MULTILINE)
        # Also find an add inside a block or after a semicolon.
        additions = r"((?:[\w/-]+/)?\badd)\b([^};\n]*)"
        for command, settings in re.findall(additions, script):
            if command in fields:
                kind, field = fields[command]
                values = dict(re.findall(r"([\w-]+)=(\S+)", settings))
                objects.append((kind, f"{field}={values[field]}"))
            else:
                # OpenTofu uses the login and certificate only to
                # connect. It manages neither, so neither needs
                # an import.
                self.assertIn(command, (
                    "/certificate/add",
                    "/user/add",
                    "/user/group/add",
                ))

        imports = (FIRST_RUN / "imports.tf").read_text()
        comments = r"#[^\n]*|//[^\n]*|/\*.*?\*/"
        imports = re.sub(comments, "", imports, flags=re.DOTALL)
        pairs = re.findall(
            r'import\s*\{\s*to\s*=\s*module\.\w+\.routeros_(\w+)'
            r'\.\S+\s+id\s*=\s*"([^"]+)"\s*\}',
            imports,
        )
        self.assertTrue(objects)
        self.assertEqual(len(objects), len(set(objects)))
        self.assertEqual(len(pairs), imports.count("import {"))
        self.assertCountEqual(objects, pairs)
