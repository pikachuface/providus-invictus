from tests.agents.trace.fixtures.trial import EXCLUDED, Trial


class GitTests(Trial):
    def test_hunk(self):
        """Changes - Select a deletion and omit a distant edit"""
        middle = b"unchanged\n" * 12
        base = self.snapshot(b"old\n" + middle + b"last\n")
        changed = b"first\n" + middle + EXCLUDED.encode() + b"\n"
        head = self.snapshot(changed, base)
        self.data.update(base=base, head=head)
        self.selected.update(side="old", line=1, revision=head)

        diff = self.accepted()["changes"][0]["diff"]
        self.assertIn("-old\n+first\n unchanged", diff)

    def test_anchors(self):
        """Changes - Reject context, directories and unpinned refs"""
        for key, value in [
            ("revision", "HEAD"),
            ("revision", self.base),
            ("revision", self.snapshot(b"unrelated", self.base)),
            ("revision", "0" * 40),
            ("path", "."),
            ("path", "../shipping.py"),
            ("path", "*.py"),
            ("line", True),
            ("line", 1),
            ("line", 3),
        ]:
            with self.subTest(key=key, value=value):
                original = self.selected[key]
                self.selected[key] = value
                self.rejected()
                self.selected[key] = original

    def test_working_tree(self):
        """Changes - Ignore local files and diff attributes"""
        path = self.directory / "shipping.py"
        path.write_text(EXCLUDED)
        attributes = self.directory / ".gitattributes"
        attributes.write_text("shipping.py -diff\n")

        self.assertEqual(self.accepted(), self.report)
        self.assertEqual(path.read_text(), EXCLUDED)

    def test_related_changes(self):
        """Changes - Link two files and a follow-up to one request"""
        code = b"def count(order):\n    return len(order.parcels)\n"
        tests = b"assert count(example) == 2\n"
        edit = self.snapshot(code, self.base, tests)
        followup = b"assert count(second_order) == 3\n"
        all_tests = tests + followup
        self.data["head"] = self.snapshot(code, edit, all_tests)
        self.selected["revision"] = edit
        check = dict(
            self.selected,
            id="test",
            path="test_shipping.py",
            line=1,
            links=self.selected["links"][:1],
        )
        later = dict(
            check, id="later", revision=self.data["head"], line=2
        )
        self.data["changes"].extend([check, later])

        first, second, third = self.accepted()["changes"]
        self.assertIn("+    return len", first["diff"])
        self.assertIn("+assert count(example)", second["diff"])
        self.assertIn("+assert count(second_order)", third["diff"])
        self.assertEqual(third["parent"], edit)
        for change in (first, second, third):
            link = change["links"][0]
            self.assertEqual(link["observation"], "request")

    def test_blank_context(self):
        """Git configuration - Count blank context on both sides"""
        before = b"def count(order):\n\n"
        after = before + (
            b"    return len(order.parcels)\n"
            b"    return other(other)\n"
        )
        base = self.snapshot(before)
        head = self.snapshot(after, base)
        self.data.update(base=base, head=head)
        self.selected.update(revision=head, line=3)

        for setting in ("true", "false"):
            with self.subTest(setting=setting):
                self.git("config", "diff.suppressBlankEmpty", setting)
                self.output = self.directory / f"{setting}.json"
                report = self.accepted()
                diff = report["changes"][0]["diff"]
                self.assertIn("\n \n+    return len", diff)

                target = self.directory / f"{setting}.html"
                result = self.run_trace("render", self.output, target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(
                    'class="add target"><i></i><i>3</i>'
                    '<b>+    return len(order.parcels)</b>',
                    target.read_text(),
                )

    def test_context_line(self):
        """Changes - Identify the change pointing at context"""
        context = dict(self.selected, id="context", line=1)
        self.data["changes"].append(context)

        result = self.select()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr,
            "Trace failed. Change 2. "
            "Select a changed line on the chosen side.\n",
        )
        self.assertFalse(self.output.exists())
