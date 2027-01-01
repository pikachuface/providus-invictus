import os
from unittest.mock import patch

from ...fixtures.screen import visible
from ...fixtures.trial import Trial, observes


class TemplateTests(Trial):
    @observes([True, True, True])
    async def test_describe_existing(self):
        from command import application
        from adapters.files import load

        self.encrypt({"ACCOUNT": self.secret})
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            orphan = "no template" in visible(app.screen)
            await pilot.press("t")
            public = "not encrypted" in visible(app.screen)
            self.assertEqual(app.focused.value, "ACCOUNT")

            await pilot.press("tab", *"Login", "ctrl+s")
            self.assertIn("Login", visible(app.screen))

        file = load(self.root, "network/wifi")
        return [orphan, public, file.entries == {"ACCOUNT": {"description": "Login"}}]

    @observes([True, True, True])
    async def test_new_file_and_entry(self):
        from command import application
        from adapters.files import load

        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("n", *"network/wifi", "enter")
            empty = load(self.root, "network/wifi").entries == {}
            await pilot.press("t", "ctrl+n", *"NAME", "tab", *"Login", "tab", "2", "5",
                              "tab", *"Details", "ctrl+s")
            browser = visible(app.screen)
            fields = load(self.root, "network/wifi").entries["NAME"]
            self.assertEqual(fields, {"description": "Login", "random_length": 25, "details": "Details"})
            return [empty, "NAME" in browser, "missing" in browser]

    @observes([True, True, True, True])
    async def test_delete_while_typing(self):
        from command import application

        self.describe("ACCOUNT", "KEEP")
        self.encrypt({"ACCOUNT": self.secret, "KEEP": self.other})
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("t", "ctrl+d")
            question = visible(app.screen)
            await pilot.press("n")
            declined = self.decrypt() == {"ACCOUNT": self.secret, "KEEP": self.other}
            await pilot.press("tab", "tab", "tab", "ctrl+d", "y")
            await pilot.pause()
            return ["ACCOUNT" in question, "value" in question, declined,
                    self.decrypt() == {"KEEP": self.other} and "ACCOUNT" not in visible(app.screen)]

    @observes(["no template", "missing"])
    async def test_partial_save_reloads_both_files(self):
        from command import application

        replace = os.replace

        def fail_template(source, target):
            if target == self.template:
                raise PermissionError()
            replace(source, target)

        outcomes = []
        for action, state in ((("N", "E", "W", "ctrl+s"), "no template"), (("ctrl+d", "y"), "missing")):
            self.describe("ACCOUNT", "KEEP")
            self.encrypt({"ACCOUNT": self.secret, "KEEP": self.other})
            app = application(self.root)
            async with app.run_test(size=(80, 24)) as pilot:
                await pilot.press("t")
                with patch("os.replace", fail_template):
                    await pilot.press(*action)
                    await pilot.pause()
                result = visible(app.screen)
                self.assertIn("Values saved", result)
                self.assertIn("Template unchanged", result)
                if state in result:
                    outcomes.append(state)
                values = {"KEEP": self.other}
                if state == "no template":
                    values["NEW"] = self.secret
                    self.assertIn("NEW", result)
                self.assertEqual(self.decrypt(), values)
        return outcomes
