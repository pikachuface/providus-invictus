from ..fixtures.trial import Trial, observes


class FileTests(Trial):
    @observes({"FIRST": "missing", "SECOND": "missing"})
    def test_template_alone(self):
        from adapters.files import load

        self.describe("FIRST", "SECOND")
        return load(self.root, "network/wifi").states

    @observes([True, True, True])
    def test_template_errors(self):
        from adapters.files import load
        from models.entries import SecretError

        errors = []
        for fields, field in (
            ("  USER: {descrption: account}", "descrption"),
            ("  USER: {description: one}\n  USER: {description: two}", "USER"),
            ("  USER:\n    description: one\n    description: two", "description"),
        ):
            self.template.write_text("secrets:\n" + fields + "\n")
            with self.assertRaises(SecretError) as caught:
                load(self.root, "network/wifi")
            errors.append(all(word in str(caught.exception) for word in ("network/wifi", "USER", field)))
        return errors

    @observes(["network/wifi"])
    def test_no_escape_or_links(self):
        from adapters.files import discover, load
        from models.entries import SecretError

        self.describe("USER")
        self.encrypt({"USER": self.secret})
        for name in ("", ".", "../other", "/tmp/file", "network//wifi", "backup/../network/wifi"):
            with self.assertRaises(SecretError):
                load(self.root, name)

        names = list(discover(self.root))
        for path in (self.encrypted, self.template, self.template.parent,
                     self.encrypted.parent, self.files, self.files.parent):
            moved = path.rename(self.home / "outside")
            path.symlink_to(moved)
            with self.assertRaises(SecretError):
                load(self.root, "network/wifi")
            path.unlink()
            moved.rename(path)

        (self.home / "linked").hardlink_to(self.encrypted)
        with self.assertRaises(SecretError):
            load(self.root, "network/wifi")
        return names
