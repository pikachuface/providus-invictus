import os

from ...fixtures.screen import visible
from ...fixtures.trial import Trial, observes


class BrowserTests(Trial):
    @observes({"states": ["missing", "empty", "••••••"], "key_help": True, "other_causes": True})
    async def test_states_without_key(self):
        from command import application

        self.describe("ACCOUNT", "BLANK", "MISSING")
        self.encrypt({"ACCOUNT": self.secret, "BLANK": ""})
        self.key.unlink()
        app = application(self.root)

        async with app.run_test(size=(80, 24)) as pilot:
            before = visible(app.screen)
            self.assertNotIn(self.secret, before)
            await pilot.press("s")
            after = " ".join(visible(app.screen).split())
            return {
                "states": [state for state in ("missing", "empty", "••••••") if state in before],
                "key_help": "~/.config/sops/age/keys.txt" in after and "SOPS_AGE_KEY_FILE" in after,
                "other_causes": "hand edit" in after and "merge conflict" in after,
            }

    @observes({"readable_entry": True, "file_refused": True, "repair": True, "no_key_advice": True})
    async def test_readable_entry_explains_why_other_values_cannot_be_shown(self):
        from command import application

        self.describe("ACCOUNT", "PLAIN")
        self.encrypt({"ACCOUNT": self.secret})
        with self.encrypted.open("a") as output:
            output.write("PLAIN: exposed-text\n")

        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            self.assertIn("not encrypted", visible(app.screen))
            await pilot.press("s")
            text = " ".join(visible(app.screen).split())
            self.assertNotIn("exposed-text", text)
            self.assertNotIn(self.secret, text)
            return {
                "readable_entry": "PLAIN is readable" in text,
                "file_refused": "SOPS refuses the whole file" in text,
                "repair": "editor" in text and "t and e" in text,
                "no_key_advice": "SOPS_AGE_KEY_FILE" not in text,
            }

    @observes({"error_mark": True, "named_on_selection": True, "repair": True, "private": True})
    async def test_unlisted_readable_entry_warns_on_selection_without_a_key(self):
        from command import application

        self.template.with_name("first.yaml").write_text("secrets: {}\n")
        self.describe("TOKEN")
        self.encrypt({"TOKEN": self.secret})
        with self.encrypted.open("a") as output:
            output.write("PLAIN: typed-by-hand\n")
        self.key.unlink()

        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            before = visible(app.screen)
            self.assertNotIn("PLAIN is readable", before)
            await pilot.press("left", "down")
            selected = " ".join(visible(app.screen).split())
            self.assertIn("not encrypted", selected)
            return {
                "error_mark": "! network/wifi" in before,
                "named_on_selection": "PLAIN is readable" in selected,
                "repair": "editor" in selected and "t and e" in selected,
                "private": "typed-by-hand" not in selected and self.secret not in selected,
            }

    @observes({"saved": True, "cleared": True, "missing": True, "empty": True})
    async def test_value_feedback_lasts_until_next_action(self):
        from command import application

        self.describe("USER", "MISSING", "BLANK")
        self.encrypt({"USER": self.secret, "BLANK": ""})
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("g", "y")
            message = f"Saved USER. Commit and push {self.encrypted.relative_to(self.root)}."
            saved = message in visible(app.screen)
            await pilot.press("enter")
            cleared = "Saved USER" not in visible(app.screen)

            await pilot.press("down", "s")
            missing = "MISSING has no value yet. Press e" in visible(app.screen)
            await pilot.press("down", "s")
            return {
                "saved": saved,
                "cleared": cleared,
                "missing": missing,
                "empty": "BLANK has no value yet. Press e" in visible(app.screen),
            }

    @observes({"mark_first": True, "keys": True, "legend": True, "broken_file_selected": True})
    async def test_marks_navigation_and_search_for_invalid_file(self):
        from command import application

        self.describe("USER")
        (self.template.parent / "very-long-file-name.yaml").write_text("secrets: {BAD: {typo: abc}}")
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("/", *"wifi", "enter")
            before = visible(app.screen)
            await pilot.press("/")
            self.assertIn("Enter search", visible(app.screen))
            await pilot.press(*"very-long", "enter")
            return {
                "mark_first": "! network/very" in before,
                "keys": all(label in before for label in ("←", "→", "n new file")),
                "legend": all(label in before for label in ("✓ ready", "✗ incomplete", "! error")),
                "broken_file_selected": "typo" in visible(app.screen),
            }

    @observes({"description": True, "details": True})
    async def test_wrapped_description_and_details_keep_their_indent(self):
        from command import application

        self.template.write_text(f"""secrets:
  USER:
    description: {'first ' * 10}description-end
    details: {'second ' * 9}details-end
""")
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("enter")
            lines = visible(app.screen).splitlines()
            return {
                "description": any(line.startswith("    ") and "description-end" in line for line in lines),
                "details": any(line.startswith("    ") and "details-end" in line for line in lines),
            }

    @observes({
        "found_name": True,
        "literal_description": True,
        "details": True,
        "length": True,
    })
    async def test_details_search_and_bad_file(self):
        from command import application

        name = "TF_VAR_home_automation_password"
        self.template.write_text(f"""secrets:
  ACCOUNT:
    description: Login
  {name}:
    description: '[red]Literal'
    details: Pair devices again.
    random_length: 26
""")
        (self.template.parent / "bad.yaml").write_text("secrets:\n  FIRST: {typo: bad}\n")
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            error = visible(app.screen)
            self.assertTrue(all(word in error for word in ("network/bad", "FIRST", "typo")))
            await pilot.press("/", *"home", "enter")
            before = visible(app.screen)
            self.assertNotIn("Pair devices", before)

            await pilot.press("enter")
            expanded = visible(app.screen)
            return {
                "found_name": name in before,
                "literal_description": "[red]Literal" in before,
                "details": "Pair devices again." in expanded,
                "length": "26 characters" in expanded,
            }

    @observes(["move", "edit", "template", "search"])
    async def test_hide_on_move_or_dialog(self):
        from command import application

        self.describe("ACCOUNT", "USER")
        value = "[red]" + self.secret
        self.encrypt({"ACCOUNT": value})
        app = application(self.root)
        hidden = []
        async with app.run_test(size=(80, 24)) as pilot:
            browser = app.screen
            for key, action in (("down", "move"), ("e", "edit"), ("t", "template"), ("/", "search")):
                await pilot.press("s")
                self.assertIn(value, visible(browser))

                await pilot.press(key)
                if self.secret not in visible(browser):
                    hidden.append(action)
                await pilot.press("up" if key == "down" else "escape")
                self.assertNotIn(self.secret, visible(browser))
        return hidden

    @observes({"palette_disabled": True, "masked": True, "no_log": True, "saved": True})
    async def test_typed_value_is_saved_and_never_logged(self):
        from command import application

        self.describe("PASSWORD")
        log = self.home / "events.log"
        os.environ["TEXTUAL_LOG"] = str(log)
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            browser = app.screen
            await pilot.press("ctrl+p")
            palette_disabled = app.screen is browser
            await pilot.press("e", *self.secret)
            self.assertTrue(app.focused.value == self.secret)
            self.assertIn("Enter save", visible(app.screen))
            rendered = app.focused.render_line(0).text
            masked = bool(rendered.strip()) and self.secret not in rendered
            await pilot.press("enter")
            await pilot.pause()
            self.assertNotIn(self.secret, visible(app.screen))

        return {
            "palette_disabled": palette_disabled,
            "masked": masked,
            "no_log": not log.exists(),
            "saved": self.decrypt() == {"PASSWORD": self.secret},
        }

    @observes({"decline_kept_value": True, "length": 27, "alphanumeric": True})
    async def test_random_replacement(self):
        from command import application

        self.template.write_text("secrets:\n  ACCOUNT: {description: Login, random_length: 27}\n")
        self.encrypt({"ACCOUNT": self.secret})
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("g", "n")
            unchanged = self.decrypt()["ACCOUNT"] == self.secret
            await pilot.press("g", "y")
            password = self.decrypt()["ACCOUNT"]
            self.check_privacy(password)
            return {
                "decline_kept_value": unchanged,
                "length": len(password),
                "alphanumeric": password.isalnum(),
            }

    @observes({"existing_refused": True, "paste_refused": True, "values_kept": True})
    async def test_multiline_edit(self):
        from command import application

        self.describe("ACCOUNT", "OTHER")
        original = {"ACCOUNT": self.secret + "\nsecond", "OTHER": self.other}
        self.encrypt(original)
        app = application(self.root)
        from textual.events import Paste

        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("e")
            existing = "single-line" in visible(app.screen)

            await pilot.press("down", "e")
            app.focused.post_message(Paste(self.secret + "\r\nsecond"))
            await pilot.pause()
            pasted = "single-line" in visible(app.screen)
            await pilot.press("enter")
        return {
            "existing_refused": existing,
            "paste_refused": pasted,
            "values_kept": self.decrypt() == original,
        }

    @observes({"read_only_hint": True, "shown": True, "hidden_on_move": True})
    async def test_switch_files_and_read_only_hint(self):
        from command import application

        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        self.encrypted = self.files / "backup/restic.enc.yaml"
        self.encrypted.parent.mkdir(parents=True)
        self.encrypt({"PASSWORD": self.other})
        app = application(self.root)

        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("e", "g", "t")
            read_only = "./bin/backup rotate" in visible(app.screen)

            await pilot.press("left", "down", "right", "s")
            shown = self.secret in visible(app.screen)

            await pilot.press("left", "up")
            return {
                "read_only_hint": read_only,
                "shown": shown,
                "hidden_on_move": self.secret not in visible(app.screen),
            }

    @observes({"narrow_ellipsis": True, "wide_description": True, "password_fits": True})
    async def test_columns_follow_file_and_terminal_width(self):
        from command import application

        address = "wan_ip_configuration.address_cidr"
        password = "TF_VAR_home_automation_password"
        description = "Address and network prefix supplied by the provider"
        (self.template.parent / "isp.yaml").write_text(f"""secrets:
  {address}:
    description: {description}
  ROUTER:
    description: Gateway
""")
        (self.encrypted.parent / "isp.enc.yaml").write_text("ROUTER: readable\n")
        self.template.write_text(f"secrets:\n  {password}: {{description: Home automation key}}\n")
        app = application(self.root)

        def line(needle):
            return next(row for row in visible(app.screen).splitlines() if needle in row)

        async with app.run_test(size=(80, 24)) as pilot:
            narrow = line(address)
            gateway = line("ROUTER")
            header = line("Description")
            self.assertEqual(narrow.index("Address"), narrow.index(address) + len(address) + 1)
            self.assertEqual(narrow.index("Address"), gateway.index("Gateway"))
            self.assertEqual(narrow.index("Address"), header.index("Description"))
            self.assertEqual(narrow.index("missing"), gateway.index("not encrypted"))
            self.assertEqual(narrow.index("missing"), header.index("Value"))
            self.assertTrue(gateway.endswith("not encrypted"))

            await pilot.resize_terminal(120, 24)
            wide = line(address)
            self.assertEqual(wide.index("missing"), narrow.index("missing") + 40)
            self.assertEqual(wide.index("missing"), line("Description").index("Value"))

            await pilot.resize_terminal(80, 24)
            self.assertEqual(line(address), narrow)
            await pilot.press("left", "down", "right")
            wifi = line(password)
            self.assertTrue(wifi.endswith("missing"))
            return {
                "narrow_ellipsis": "… missing" in narrow,
                "wide_description": description in wide,
                "password_fits": password + " Home automation key" in wifi,
            }

    @observes({
        "starts_blank": True,
        "replace_warning": True,
        "empty_unchanged": True,
        "replacement_saved": True,
    })
    async def test_replacement_starts_empty(self):
        from command import application

        self.describe("ACCOUNT", "MISSING")
        self.encrypt({"ACCOUNT": self.secret})
        original = self.encrypted.stat()
        app = application(self.root)

        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("e")
            blank = app.focused.value == ""
            warning = "replace" in visible(app.screen).lower()
            await pilot.press("enter", "down", "e", "enter")
            unchanged = self.encrypted.stat().st_ino == original.st_ino
            self.assertTrue(self.decrypt() == {"ACCOUNT": self.secret})

            await pilot.press("up", "e", "end", *self.other, "enter")
            return {
                "starts_blank": blank,
                "replace_warning": warning,
                "empty_unchanged": unchanged,
                "replacement_saved": self.decrypt() == {"ACCOUNT": self.other},
            }

    @observes(["show", "edit", "save", "random", "template", "delete"])
    async def test_changed_files_reload_immediately(self):
        from command import application

        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        app = application(self.root)
        results = []
        async with app.run_test(size=(80, 24)) as pilot:
            browser = app.screen
            for action, start, finish in (
                ("show", (), ("s",)),
                ("edit", (), ("e",)),
                ("save", ("e", "x"), ("enter",)),
                ("random", ("g",), ("y",)),
                ("template", ("t", "N"), ("ctrl+s",)),
                ("delete", ("t", "ctrl+d"), ("y",)),
            ):
                if start:
                    await pilot.press(*start)
                added = "EXTERNAL_" + action.upper()
                self.describe("ACCOUNT", added)
                await pilot.press(*finish)
                self.assertIs(app.screen, browser, action)
                text = visible(browser)
                self.assertIn(added, text, action)
                self.assertNotIn(self.secret, text)
                self.assertTrue(self.decrypt() == {"ACCOUNT": self.secret})
                notice = ("changed on disk", "loaded again", "nothing was saved")
                if all(part in text.lower() for part in notice):
                    results.append(action)
        return results
