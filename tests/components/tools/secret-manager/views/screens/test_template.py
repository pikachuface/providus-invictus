import os
from unittest.mock import patch

from ...fixtures.screen import move_and_press, run_screen, visible
from ...fixtures.trial import Trial, observes


class TemplateTests(Trial):
    @observes({"no_template": True, "public_warning": True, "described": True})
    async def test_describe_existing(self):
        from adapters.files import load

        self.encrypt({"ACCOUNT": self.secret})
        async with run_screen(self.root) as (app, pilot):
            orphan = "no template" in visible(app.screen)
            await pilot.press("t")
            public = "not encrypted" in visible(app.screen)
            self.assertIn("Esc discard and go back", visible(app.screen))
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
        from adapters.files import load

        async with run_screen(self.root) as (app, pilot):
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
        "named_entry_and_file": True,
        "mentions_value": True,
        "decline_kept_value": True,
        "only_selected_deleted": True,
    })
    async def test_delete_asks_first_and_removes_only_that_entry(self):
        self.describe("ACCOUNT", "KEEP")
        self.encrypt({"ACCOUNT": self.secret, "KEEP": self.other})
        async with run_screen(self.root) as (app, pilot):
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
                "named_entry_and_file": "Delete ACCOUNT and its value from network/wifi?" in question,
                "mentions_value": "value" in question,
                "decline_kept_value": declined,
                "only_selected_deleted": (
                    self.decrypt() == {"KEEP": self.other} and not any("ACCOUNT" in row for row in rows)
                ),
            }

    def fail_template_replacement(self, *, break_template=False):
        replace = os.replace

        def fail_template(source, target):
            if target == self.template:
                if break_template:
                    self.template.write_text("secrets: [")
                raise PermissionError()
            replace(source, target)

        return patch("os.replace", fail_template)

    @observes({"only_prod_renamed": True, "renamed_entry_selected": True})
    async def test_template_save_returns_to_the_file_named_in_the_form(self):
        dev = self.prepare_file_switch()
        async with run_screen(self.root) as (app, pilot):
            browser = app.screen
            files = browser.query_one("#files")
            await pilot.press("left")
            await move_and_press(app, pilot, "t")
            self.assertIn("Template entry · network/prod", visible(app.screen))
            self.assertEqual(app.focused.value, "PASSWORD")

            files.action_cursor_up()
            await pilot.pause()
            await pilot.press(*"RENAMED", "ctrl+s")
            self.assertEqual(files.highlighted_option.id, "network/prod")
            self.assertTrue(self.decrypt(dev) == {"PASSWORD": self.secret, "KEEP": "dev"})
            return {
                "only_prod_renamed": self.decrypt() == {"RENAMED": self.other, "KEEP": "prod"},
                "renamed_entry_selected": browser.query_one("#entries").highlighted_option.id == "RENAMED",
            }

    @observes({"dev_untouched": True, "prod_deleted": True})
    async def test_partial_delete_retries_in_the_file_named_in_the_question(self):
        from adapters.files import load

        dev = self.prepare_file_switch()
        async with run_screen(self.root) as (app, pilot):
            browser = app.screen
            await pilot.press("left")
            await move_and_press(app, pilot, "t")
            await pilot.press("ctrl+d")
            question = "Delete PASSWORD and its value from network/prod?"
            self.assertIn(question, visible(app.screen))

            browser.query_one("#files").action_cursor_up()
            await pilot.pause()
            with self.fail_template_replacement():
                await pilot.press("y")
            self.assertIn("Value deleted", visible(browser))
            self.assertTrue(self.decrypt() == {"KEEP": "prod"})
            self.assertTrue(self.decrypt(dev) == {"PASSWORD": self.secret, "KEEP": "dev"})

            await pilot.press("t", "ctrl+d")
            self.assertIn(question, visible(app.screen))
            await pilot.press("y")
            prod = load(self.root, "network/prod")
            return {
                "dev_untouched": self.decrypt(dev) == {"PASSWORD": self.secret, "KEEP": "dev"},
                "prod_deleted": self.decrypt() == {"KEEP": "prod"} and list(prod.entries) == ["KEEP"],
            }

    @observes({"listed": True, "unlisted": True, "no_template": True})
    async def test_partial_rename_selects_the_moved_value_for_recovery(self):
        from adapters.files import load

        recovered = {}
        for case in ("listed", "unlisted", "no_template"):
            if case == "listed":
                self.describe("KEEP", "ACCOUNT")
            elif case == "unlisted":
                self.describe("KEEP")
            else:
                self.template.unlink(missing_ok=True)
            self.encrypt({"KEEP": self.other, "ACCOUNT": self.secret})
            async with run_screen(self.root) as (app, pilot):
                await pilot.press("down", "t", *"NEW")
                if case != "listed":
                    await pilot.press("tab", *"Login")
                with self.fail_template_replacement(), patch("os.link", side_effect=PermissionError):
                    await pilot.press("ctrl+s")

                notice = str(app.screen.query_one("#message").content)
                self.assertIn("moved to NEW", notice, case)
                self.assertIn("Press t", notice, case)
                self.assertIn("no template", visible(app.screen), case)
                self.assertTrue(
                    self.decrypt() == {"KEEP": self.other, "NEW": self.secret},
                    f"{case} must preserve KEEP and move ACCOUNT to NEW",
                )
                if case != "listed":
                    self.assertNotIn("ACCOUNT", notice, case)
                    self.assertNotIn("Ctrl+D", notice, case)

                await pilot.press("t")
                self.assertEqual(app.focused.value, "NEW", case)
                await pilot.press("tab", *"Login", "ctrl+s")
                if case == "listed":
                    self.assertIn("ACCOUNT", notice)
                    self.assertIn("Ctrl+D", notice)
                    await pilot.press("up", "t", "ctrl+d")
                    self.assertIn("Delete ACCOUNT and its value from network/wifi?", visible(app.screen))
                    await pilot.press("y")

                file = load(self.root, "network/wifi")
                self.assertEqual(file.entries["NEW"]["description"], "Login")
                self.assertNotIn("ACCOUNT", file.entries)
                recovered[case] = self.decrypt() == {"KEEP": self.other, "NEW": self.secret}
        return recovered

    @observes({"old_entry_removed": True, "other_value_kept": True})
    async def test_partial_delete_retries_only_the_missing_entry(self):
        from adapters.files import load

        self.describe("KEEP", "ACCOUNT")
        self.encrypt({"KEEP": self.other, "ACCOUNT": self.secret})
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("down", "t", "ctrl+d")
            with self.fail_template_replacement(break_template=True):
                await pilot.press("y")
            notice = str(app.screen.query_one("#message").content)
            self.assertTrue(self.decrypt() == {"KEEP": self.other}, "Only ACCOUNT should be deleted")
            self.assertIn("Value deleted", notice)
            self.assertNotIn("Nothing was saved", notice)

        self.describe("KEEP", "ACCOUNT")
        self.encrypt({"KEEP": self.other, "ACCOUNT": self.secret})
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("down", "t", "ctrl+d")
            with self.fail_template_replacement():
                await pilot.press("y")
            notice = str(app.screen.query_one("#message").content)
            self.assertIn("Value deleted", notice)
            self.assertIn("ACCOUNT", notice)
            self.assertIn("Ctrl+D", notice)
            self.assertIn("missing", visible(app.screen))
            self.assertTrue(self.decrypt() == {"KEEP": self.other})

            await pilot.press("t", "ctrl+d")
            self.assertIn("Delete ACCOUNT and its value from network/wifi?", visible(app.screen))
            await pilot.press("y")
            return {
                "old_entry_removed": list(load(self.root, "network/wifi").entries) == ["KEEP"],
                "other_value_kept": self.decrypt() == {"KEEP": self.other},
            }

    @observes({"existing_template": True, "no_template": True})
    async def test_unlisted_deletion_leaves_template_alone(self):
        untouched = {}
        for case in ("no_template", "existing_template"):
            if case == "existing_template":
                self.describe("KEEP")
                before = self.template.stat()
            self.encrypt({"KEEP": self.other, "ACCOUNT": self.secret})
            async with run_screen(self.root) as (app, pilot):
                await pilot.press("down", "t", "ctrl+d")
                self.assertIn("Delete ACCOUNT and its value from network/wifi?", visible(app.screen))
                await pilot.press("y")
                notice = str(app.screen.query_one("#message").content)
                path = self.encrypted.relative_to(self.root)
                self.assertEqual(notice, f"Deleted ACCOUNT. Commit and push {path}.")
                self.assertTrue(self.decrypt() == {"KEEP": self.other})
                if case == "existing_template":
                    after = self.template.stat()
                    untouched[case] = before.st_ino == after.st_ino and before.st_mtime_ns == after.st_mtime_ns
                else:
                    untouched[case] = not self.template.exists()
        return untouched

    @observes({"rename": True, "delete": True})
    async def test_rename_and_delete_list_both_files_to_commit(self):
        self.describe("ACCOUNT", "KEEP")
        self.encrypt({"ACCOUNT": self.secret, "KEEP": self.other})
        paths = [str(path.relative_to(self.root)) for path in (self.template, self.encrypted)]
        async with run_screen(self.root) as (app, pilot):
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
        self.describe("ACCOUNT")
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("t", "ctrl+n", "ctrl+s")
            asks = "API_TOKEN" in visible(app.screen)
            await pilot.press("A")
            return {"asks_for_name": asks, "stale_error_gone": "API_TOKEN" not in visible(app.screen)}
