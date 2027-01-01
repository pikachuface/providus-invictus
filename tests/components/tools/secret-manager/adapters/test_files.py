from ..fixtures.trial import Trial, observes


class FileTests(Trial):
    @observes({"FIRST": "missing", "SECOND": "missing"})
    def test_template_alone(self):
        from adapters.files import load

        self.describe("FIRST", "SECOND")
        return load(self.root, "network/wifi").states

    @observes({"misspelled_field": True, "repeated_entry": True, "repeated_field": True})
    def test_template_errors(self):
        from adapters.files import load
        from models.entries import SecretError

        errors = {}
        for case, fields, field in (
            ("misspelled_field", "  USER: {descrption: account}", "descrption"),
            ("repeated_entry", "  USER: {description: one}\n  USER: {description: two}", "USER"),
            ("repeated_field", "  USER:\n    description: one\n    description: two", "description"),
        ):
            self.template.write_text("secrets:\n" + fields + "\n")
            with self.assertRaises(SecretError, msg=case) as caught:
                load(self.root, "network/wifi")
            errors[case] = all(word in str(caught.exception) for word in ("network/wifi", "USER", field))
        return errors

    @observes(["network/wifi"])
    def test_no_escape_or_symbolic_links(self):
        from adapters.files import discover, load
        from models.entries import SecretError

        self.describe("USER")
        self.encrypt({"USER": self.secret})
        for name in ("", ".", "../other", "/tmp/file", "network//wifi", "backup/../network/wifi"):
            with self.assertRaises(SecretError, msg=f"Accepted invalid file name {name!r}"):
                load(self.root, name)

        names = list(discover(self.root))
        for path in (self.encrypted, self.template, self.template.parent,
                     self.encrypted.parent, self.files, self.files.parent):
            moved = path.rename(self.home / "outside")
            path.symlink_to(moved)
            message = f"Followed a symbolic link at {path.relative_to(self.root)}"
            with self.assertRaises(SecretError, msg=message):
                load(self.root, "network/wifi")
            path.unlink()
            moved.rename(path)

        (self.home / "linked").hardlink_to(self.encrypted)
        self.assertTrue(load(self.root, "network/wifi").ready)
        return names

    @observes({"path": True, "line": True, "valid_example": True})
    def test_errors_point_to_template_line_or_valid_file_name(self):
        from adapters.files import load
        from models.entries import SecretError

        self.template.write_text("secrets:\n  FIRST: ]\n")
        with self.assertRaises(SecretError) as malformed:
            load(self.root, "network/wifi")
        with self.assertRaises(SecretError) as invalid:
            load(self.root, "wifi password")
        return {
            "path": str(self.template.relative_to(self.root)) in str(malformed.exception),
            "line": "line 2" in str(malformed.exception),
            "valid_example": "letters" in str(invalid.exception) and "network/wifi" in str(invalid.exception),
        }

    @observes({
        "entry": True, "group_member": True,
        "empty_list": True, "grouped_empty_list": True,
        "null": True, "grouped_null": True,
    })
    def test_lists_and_null_are_refused_before_display(self):
        from adapters.files import load
        from models.entries import SecretError

        self.describe("ACCOUNT")
        refused = {}
        for location, values in (
            ("entry", {"ACCOUNT": [self.secret, self.other]}),
            ("group_member", {"wan": {"addresses": [self.secret]}}),
            ("empty_list", {"ACCOUNT": []}),
            ("grouped_empty_list", {"wan": {"addresses": []}}),
            ("null", {"ACCOUNT": None}),
            ("grouped_null", {"wan": {"address": None}}),
        ):
            self.encrypt(values)
            with self.assertRaises(SecretError, msg=location) as caught:
                load(self.root, "network/wifi")
            message = str(caught.exception)
            self.assertNotIn("readable", message)
            refused[location] = all(word in message.lower() for word in ("network/wifi", "list", "null"))
        return refused
