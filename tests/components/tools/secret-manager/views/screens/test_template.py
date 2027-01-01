import os
from unittest.mock import patch

from ...fixtures.screen import visible
from ...fixtures.trial import Trial, observes


class TemplateTests(Trial):
    @observes({"no_template": True, "public_warning": True, "described": True})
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
            message = f"Saved ACCOUNT. Commit and push {self.template.relative_to(self.root)}."
            self.assertIn(message, " ".join(visible(app.screen).split()))

        file = load(self.root, "network/wifi")
        return {
            "no_template": orphan,
            "public_warning": public,
            "described": file.entries == {"ACCOUNT": {"description": "Login"}},
        }

    @observes({"empty_template": True, "entry_listed": True, "missing": True})
    async def test_new_file_and_entry(self):
        from command import application
        from adapters.files import load

        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("n")
            self.assertIn("Enter create", visible(app.screen))
            await pilot.press(*"network/wifi", "enter")
            self.assertIn("Saved network/wifi", visible(app.screen))
            empty = load(self.root, "network/wifi").entries == {}
            await pilot.press("t", "ctrl+n", *"NAME", "tab", *"Login", "tab", "2", "5",
                              "tab", *"Details", "ctrl+s")
            browser = visible(app.screen)
            fields = load(self.root, "network/wifi").entries["NAME"]
            self.assertEqual(fields, {"description": "Login", "random_length": 25, "details": "Details"})
            return {
                "empty_template": empty,
                "entry_listed": "NAME" in browser,
                "missing": "missing" in browser,
            }

    @observes({
        "named_entry": True,
        "mentions_value": True,
        "decline_kept_value": True,
        "only_selected_deleted": True,
    })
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
            entries = app.screen.query_one("#entries")
            rows = [entries.render_line(y).text for y in range(entries.size.height)]
            self.assertTrue(any("KEEP" in row for row in rows))
            return {
                "named_entry": "ACCOUNT" in question,
                "mentions_value": "value" in question,
                "decline_kept_value": declined,
                "only_selected_deleted": (
                    self.decrypt() == {"KEEP": self.other} and not any("ACCOUNT" in row for row in rows)
                ),
            }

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
                notice = " ".join(result.split())
                self.assertIn("Ctrl+D", notice)
                self.assertIn("ACCOUNT", notice)
                self.assertIn("moved to NEW" if state == "no template" else "deleted", notice)
                if state in result:
                    outcomes.append(state)
                values = {"KEEP": self.other}
                if state == "no template":
                    values["NEW"] = self.secret
                    self.assertIn("NEW", result)
                self.assertEqual(self.decrypt(), values)
        return outcomes

    @observes({"rename": True, "delete": True})
    async def test_rename_and_delete_list_both_files_to_commit(self):
        from command import application

        self.describe("ACCOUNT", "KEEP")
        self.encrypt({"ACCOUNT": self.secret, "KEEP": self.other})
        paths = [str(path.relative_to(self.root)) for path in (self.template, self.encrypted)]
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("t", *"NEW", "ctrl+s")
            renamed = visible(app.screen)
            await pilot.press("t", "ctrl+d", "y")
            deleted = visible(app.screen)
            return {
                "rename": all(part in renamed for part in ["Saved NEW.", *paths]),
                "delete": all(part in deleted for part in ["Deleted NEW. Commit and push", *paths]),
            }

    @observes({"asks_for_name": True, "stale_error_gone": True})
    async def test_typing_a_name_clears_the_previous_error(self):
        from command import application

        self.describe("ACCOUNT")
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("t", "ctrl+n", "ctrl+s")
            asks = "API_TOKEN" in visible(app.screen)
            await pilot.press("A")
            return {"asks_for_name": asks, "stale_error_gone": "API_TOKEN" not in visible(app.screen)}
