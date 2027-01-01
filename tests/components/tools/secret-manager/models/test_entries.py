import unittest
from importlib import import_module

entries = import_module("tools.secret-manager.models.entries")


class EntryTests(unittest.TestCase):
    def test_states_without_a_key(self):
        names = ["ABSENT", "BLANK", "SET", "PLAIN", "NUMBER", "MARKER"]
        stored = {
            "BLANK": "",
            "SET": "ENC[future-cipher,data:AA==,iv:AA==,tag:AA==,type:str]",
            "PLAIN": "text",
            "NUMBER": 4,
            "MARKER": "ENC[example]",
        }

        self.assertEqual(entries.states(names, stored), {
            "ABSENT": "missing",
            "BLANK": "empty",
            "SET": "••••••",
            "PLAIN": "not encrypted",
            "NUMBER": "not encrypted",
            "MARKER": "not encrypted",
        })

    def test_template(self):
        fields = {"description": "WAN", "details": "Line one\nLine two", "random_length": 21}
        entries.validate_template({"description": "Router", "secrets": {"wan.gateway": fields}})
        entries.validate_template({"secrets": {}})

        for invalid in (
            {"secrets": [], "description": "file"},
            {"secrets": {}, "desc": "file"},
            {"secrets": {"A": {}}},
            {"secrets": {"A": {"description": " "}}},
            {"secrets": {"A": {**fields, "random_length": True}}},
            {"secrets": {"A": {**fields, "random_length": 0}}},
            {"secrets": {"A": {**fields, "details": 1}}},
            {"secrets": {"A": fields, "A.B": fields}},
        ):
            with self.subTest(template=invalid), self.assertRaises(entries.SecretError):
                entries.validate_template(invalid)

    def test_invalid_or_reserved_name(self):
        for name in (
            "1USER", "a-b", ".part", "a.b.c", "sops", "sops.part",
            "A_unencrypted", "A_unencrypted.part", "A.part_unencrypted",
        ):
            with self.subTest(name=name), self.assertRaises(entries.SecretError):
                entries.validate_template({"secrets": {name: {"description": "Example"}}})

    def test_invalid_names_explain_how_to_fix_them(self):
        with self.assertRaisesRegex(entries.SecretError, "API_TOKEN"):
            entries.validate_name("")
        with self.assertRaisesRegex(entries.SecretError, "digits"):
            entries.validate_name("1USER")

    def test_random_password(self):
        password = entries.random_password(31)

        self.assertEqual(len(password), 31)
        self.assertRegex(password, "^[a-zA-Z0-9]+$")
        self.assertNotEqual(password, entries.random_password(31))
