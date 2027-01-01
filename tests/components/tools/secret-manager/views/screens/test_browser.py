import os

from ...fixtures.screen import visible
from ...fixtures.trial import Trial, observes


class BrowserTests(Trial):
    @observes(["missing", "empty", "••••••", "not encrypted", "SOPS_AGE_KEY_FILE"])
    async def test_states_without_key(self):
        from command import application

        self.describe("ACCOUNT", "BLANK", "MISSING", "PLAIN")
        self.encrypt({"ACCOUNT": self.secret, "BLANK": ""})
        self.key.unlink()
        with self.encrypted.open("a") as output:
            output.write("PLAIN: readable\n")
        app = application(self.root)

        async with app.run_test(size=(80, 24)) as pilot:
            before = visible(app.screen)
            self.assertNotIn("readable", before)
            await pilot.press("s")
            after = visible(app.screen)
            return [state for state in ("missing", "empty", "••••••", "not encrypted") if state in before] + [
                word for word in ("SOPS_AGE_KEY_FILE",) if word in after
            ]

    @observes([True, True, True, True])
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
            return [name in before, "[red]Literal" in before,
                    "Pair devices again." in expanded, "26 characters" in expanded]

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

    @observes([True, True, True])
    async def test_logging_and_value_edit(self):
        from command import application

        self.describe("PASSWORD")
        log = self.home / "events.log"
        os.environ["TEXTUAL_LOG"] = str(log)
        app = application(self.root)
        async with app.run_test(size=(80, 24)) as pilot:
            browser = app.screen
            await pilot.press("ctrl+p")
            palette_disabled = app.screen is browser
            await pilot.press("e", *self.secret, "enter")
            await pilot.pause()
            self.assertNotIn(self.secret, visible(app.screen))

        return [palette_disabled, not log.exists(), self.decrypt() == {"PASSWORD": self.secret}]

    @observes([True, 27, True])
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
            return [unchanged, len(password), password.isalnum()]

    @observes([True, True, True])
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
        return [existing, pasted, self.decrypt() == original]

    @observes([True, True, True])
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
            return [read_only, shown, self.secret not in visible(app.screen)]

    @observes([True, True, True])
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
            return [
                "… missing" in narrow,
                description in wide,
                password + " Home automation key" in wifi,
            ]

    @observes([True, True, True, True])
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
            return [blank, warning, unchanged, self.decrypt() == {"ACCOUNT": self.other}]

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
                notice = ("changed on disk", "loaded again", "wasn't saved")
                if all(part in text.lower() for part in notice):
                    results.append(action)
        return results
