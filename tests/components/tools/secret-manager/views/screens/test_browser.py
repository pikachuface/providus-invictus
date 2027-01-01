import os

from ...fixtures.screen import move_and_press, run_screen, visible
from ...fixtures.trial import Trial, observes


class BrowserTests(Trial):
    @observes({"dev_untouched": True, "prod_edited": True})
    async def test_down_and_edit_in_one_batch_follow_input_order(self):
        from textual.events import Key

        dev = self.prepare_file_switch()
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("left")
            app.post_message(Key("down", None))
            app.post_message(Key("e", "e"))
            await pilot.pause()
            self.assertIn("PASSWORD in network/prod", visible(app.screen))
            await pilot.press("x", "enter")
            return {
                "dev_untouched": self.decrypt(dev) == {"PASSWORD": self.secret, "KEEP": "dev"},
                "prod_edited": self.decrypt() == {"PASSWORD": "x", "KEEP": "prod"},
            }

    @observes({"edit": True, "random": True})
    async def test_value_changes_follow_the_question_after_a_file_switch(self):
        results = {}
        for action, key, answer in (("edit", "e", ("x", "enter")), ("random", "g", ("y",))):
            dev = self.prepare_file_switch()
            async with run_screen(self.root) as (app, pilot):
                browser = app.screen
                files = browser.query_one("#files")
                entries = browser.query_one("#entries")
                await pilot.press("left")
                await move_and_press(app, pilot, key)
                self.assertEqual(files.highlighted_option.id, "network/prod")
                self.assertIn("PASSWORD in network/prod", visible(app.screen), action)

                # A later selection change behind the prompt must not redirect the answer.
                files.action_cursor_up()
                await pilot.pause()
                entries.action_cursor_down()
                await pilot.pause()
                self.assertEqual(files.highlighted_option.id, "network/dev")
                self.assertEqual(entries.highlighted_option.id, "KEEP")
                await pilot.press(*answer)

                self.assertTrue(
                    self.decrypt(dev) == {"PASSWORD": self.secret, "KEEP": "dev"},
                    f"{action} changed dev after asking about prod",
                )
                self.assertEqual(files.highlighted_option.id, "network/prod")
                self.assertEqual(entries.highlighted_option.id, "PASSWORD")
                values = self.decrypt()
                self.assertEqual(values["KEEP"], "prod")
                if action == "edit":
                    results[action] = values["PASSWORD"] == "x"
                else:
                    results[action] = values["PASSWORD"] not in ("", self.other, self.secret)
        return results

    @observes({"file": True, "entry": True})
    async def test_show_follows_the_highlighted_row(self):
        self.prepare_file_switch()
        async with run_screen(self.root) as (app, pilot):
            entries = app.screen.query_one("#entries")
            await pilot.press("left")
            await move_and_press(app, pilot, "s")
            self.assertEqual(app.screen.query_one("#files").highlighted_option.id, "network/prod")
            self.assertEqual(entries.highlighted_option.id, "PASSWORD")
            text = visible(app.screen)
            self.assertNotIn(self.secret, text)
            shown_in_prod = self.other in text and self.other in entries.highlighted_option.prompt

            await pilot.press("right")
            await move_and_press(app, pilot, "s")
            self.assertEqual(entries.highlighted_option.id, "KEEP")
            text = visible(app.screen)
            self.assertNotIn(self.other, text)
            shown_in_keep = "prod" in text.split() and "prod" in entries.highlighted_option.prompt
            return {"file": shown_in_prod, "entry": shown_in_keep}

    @observes({"states": ["missing", "empty", "••••••"], "key_help": True, "other_causes": True})
    async def test_states_without_key(self):
        self.describe("ACCOUNT", "BLANK", "MISSING")
        self.encrypt({"ACCOUNT": self.secret, "BLANK": ""})
        self.key.unlink()

        async with run_screen(self.root) as (app, pilot):
            before = visible(app.screen)
            self.assertNotIn(self.secret, before)
            await pilot.press("s")
            after = " ".join(visible(app.screen).split())
            return {
                "states": [state for state in ("missing", "empty", "••••••") if state in before],
                "key_help": "~/.config/sops/age/keys.txt" in after and "SOPS_AGE_KEY_FILE" in after,
                "other_causes": "hand edit" in after and "merge conflict" in after,
            }

    @observes({"failure_first": True, "same_advice": True, "both_values_accessible": True})
    async def test_handwritten_line_can_be_removed_and_value_entered_again(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        line = "PLAIN: typed-by-hand\n"
        with self.encrypted.open("a") as output:
            output.write(line)

        async with run_screen(self.root) as (app, pilot):
            browser = app.screen
            entries = browser.query_one("#entries")
            message = browser.query_one("#message")
            await pilot.press("down")
            self.assertEqual(entries.highlighted_option.id, "PLAIN")
            warning = str(message.content)
            self.assertIn("PLAIN is readable", warning)
            self.assertIn("by hand", warning)
            self.assertIn("remove it, then add it again with t and e", warning)
            self.assertNotIn("SOPS", warning)

            await pilot.press("s")
            failure = str(message.content)
            self.assertNotIn("typed-by-hand", failure)
            self.assertNotIn(self.secret, failure)
            self.assertNotIn("SOPS_AGE_KEY_FILE", failure)

            self.encrypted.write_text(self.encrypted.read_text().removesuffix(line))
            await pilot.press("e")
            self.assertIsNone(entries.highlighted, "Reload selected ACCOUNT after PLAIN disappeared")
            notice = str(message.content)
            self.assertIn("PLAIN is gone", notice)
            self.assertNotIn("Try again", notice)

            for key in ("e", "g", "s", "enter"):
                await pilot.press(key)
                self.assertIs(app.screen, browser, key)
                self.assertIsNone(entries.highlighted, key)
                self.assertEqual(str(message.content), notice, key)
                self.assertNotIn(self.secret, visible(browser), key)
                self.assertNotIn("▾ ACCOUNT", visible(browser), key)

            await pilot.press("t")
            self.assertEqual(app.screen.query_one("#name").value, "")
            self.assertEqual(app.screen.query_one("#description").value, "")
            await pilot.press(*"PLAIN", "tab", *"Login", "ctrl+s")
            self.assertEqual(entries.highlighted_option.id, "PLAIN")
            await pilot.press("e", *self.other, "enter")

        return {
            "failure_first": failure.startswith("SOPS could not decrypt"),
            "same_advice": failure.endswith(warning),
            "both_values_accessible": self.decrypt() == {"ACCOUNT": self.secret, "PLAIN": self.other},
        }

    @observes({"still_decrypts": True, "restored": True, "warning_cleared": True})
    async def test_sops_readable_entry_advises_restoring_an_earlier_version(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        earlier = self.encrypted.read_bytes()
        self.encrypt({"ACCOUNT": self.secret, "NOTE_unencrypted": "deliberately-readable"})

        async with run_screen(self.root) as (app, pilot):
            warning = str(app.screen.query_one("#message").content)
            self.assertIn("NOTE_unencrypted is readable", warning)
            self.assertIn("Don't commit", warning)
            self.assertIn("by hand", warning)
            self.assertIn("Otherwise restore an earlier version", warning)
            self.assertIn("Replace the secret", warning)
            self.assertIn("pushed", warning)
            self.assertNotIn("SOPS", warning)
            self.assertNotIn("deliberately-readable", warning)
            await pilot.press("s")
            shown = self.secret in visible(app.screen)

        self.encrypted.write_bytes(earlier)
        async with run_screen(self.root) as (app, pilot):
            return {
                "still_decrypts": shown,
                "restored": self.decrypt() == {"ACCOUNT": self.secret},
                "warning_cleared": "✓ network/wifi" in visible(app.screen),
            }

    @observes({"error_mark": True, "readable": True, "private": True})
    async def test_existing_readable_marker_never_looks_ready(self):
        self.describe("USER")
        with (self.root / ".sops.yaml").open("a") as config:
            config.write("    unencrypted_suffix: USER\n")
        self.encrypt({"USER": "ENC[example]"})
        self.key.unlink()

        async with run_screen(self.root) as (app, pilot):
            text = visible(app.screen)
            return {
                "error_mark": "! network/wifi" in text,
                "readable": "not encrypted" in text and "USER is readable" in text,
                "private": "ENC[example]" not in text,
            }

    @observes({"error_mark": True, "named_on_selection": True, "repair": True, "private": True})
    async def test_unlisted_readable_entry_warns_on_selection_without_a_key(self):
        self.template.with_name("first.yaml").write_text("secrets: {}\n")
        self.describe("TOKEN")
        self.encrypt({"TOKEN": self.secret})
        with self.encrypted.open("a") as output:
            output.write("PLAIN: typed-by-hand\n")
        self.key.unlink()

        async with run_screen(self.root) as (app, pilot):
            before = visible(app.screen)
            self.assertNotIn("PLAIN is readable", before)
            await pilot.press("left", "down")
            selected = " ".join(visible(app.screen).split())
            self.assertIn("not encrypted", selected)
            return {
                "error_mark": "! network/wifi" in before,
                "named_on_selection": "PLAIN is readable" in selected,
                "repair": "by hand" in selected and "restore" in selected,
                "private": "typed-by-hand" not in selected and self.secret not in selected,
            }

    @observes({"saved": True, "cleared": True, "missing": True, "empty": True})
    async def test_value_feedback_lasts_until_next_action(self):
        self.describe("USER", "MISSING", "BLANK")
        self.encrypt({"USER": self.secret, "BLANK": ""})
        async with run_screen(self.root) as (app, pilot):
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
        self.describe("USER")
        (self.template.parent / "very-long-file-name.yaml").write_text("secrets: {BAD: {typo: abc}}")
        async with run_screen(self.root) as (app, pilot):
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

    @observes({"open": True, "closed": True})
    async def test_row_stays_visible_when_details_make_the_list_scroll(self):
        self.template.write_text("""secrets:
  REPOSITORY:
    description: Backup location for the workstation archives
    details: |
      Choose the storage bucket.
      Copy its address.
      Add the region.
      Include the path.
      Check the account.
      Confirm the bucket.
  USER: {description: Login}
  PASSWORD: {description: Passphrase}
  REGION: {description: Location}
""")
        async with run_screen(self.root) as (app, pilot):
            await pilot.resize_terminal(80, 14)
            entries = app.screen.query_one("#entries")
            self.assertEqual(entries.max_scroll_y, 0, "The closed list should fit")

            # render_lines uses the displayed rows. Rendering each line anew can hide a blank row.
            def rows():
                return "\n".join(line.text for line in entries.render_lines(entries.size.region))

            self.assertIn("REPOSITORY", rows())

            await pilot.press("enter")
            self.assertGreater(entries.max_scroll_y, 0, "Opening REPOSITORY should require scrolling")
            opened = rows()

            await pilot.press("enter")
            closed = rows()
            self.assertNotIn("Choose the storage bucket.", closed, "Details stayed open")
            return {
                "open": "REPOSITORY" in opened and "Backup location for the workstation archives" in opened,
                "closed": "REPOSITORY" in closed,
            }

    @observes({"description": True, "details": True})
    async def test_wrapped_description_and_details_keep_their_indent(self):
        self.template.write_text(f"""secrets:
  USER:
    description: {'first ' * 10}description-end
    details: {'second ' * 9}details-end
""")
        async with run_screen(self.root) as (app, pilot):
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
    async def test_search_jumps_to_a_match_and_enter_opens_it(self):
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
        async with run_screen(self.root) as (app, pilot):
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
        self.describe("ACCOUNT", "USER")
        value = "[red]" + self.secret
        self.encrypt({"ACCOUNT": value})
        hidden = []
        async with run_screen(self.root) as (app, pilot):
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
        self.describe("PASSWORD")
        log = self.home / "events.log"
        os.environ["TEXTUAL_LOG"] = str(log)
        async with run_screen(self.root) as (app, pilot):
            browser = app.screen
            await pilot.press("ctrl+p")
            palette_disabled = app.screen is browser
            await pilot.press("e", *self.secret)
            self.assertTrue(app.focused.value == self.secret)
            self.assertIn("New value for PASSWORD in network/wifi", visible(app.screen))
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
        self.template.write_text("secrets:\n  ACCOUNT: {description: Login, random_length: 27}\n")
        self.encrypt({"ACCOUNT": self.secret})
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("g")
            self.assertIn("Replace the value of ACCOUNT in network/wifi?", visible(app.screen))
            await pilot.press("n")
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
        self.describe("ACCOUNT", "OTHER")
        original = {"ACCOUNT": self.secret + "\nsecond", "OTHER": self.other}
        self.encrypt(original)
        async with run_screen(self.root) as (app, pilot):
            from textual.events import Paste

            warning = "Only one line of text can be shown or edited here. Use sops edit."
            await pilot.press("s")
            self.assertIn(warning, visible(app.screen))
            await pilot.press("e")
            existing = warning in visible(app.screen)

            await pilot.press("down", "e")
            app.focused.post_message(Paste(self.secret + "\r\nsecond"))
            await pilot.pause()
            pasted = warning in visible(app.screen)
            await pilot.press("enter")
        return {
            "existing_refused": existing,
            "paste_refused": pasted,
            "values_kept": self.decrypt() == original,
        }

    @observes({"read_only_hint": True, "shown": True, "hidden_on_move": True})
    async def test_switch_files_and_read_only_hint(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        self.encrypted = self.files / "backup/restic.enc.yaml"
        self.encrypted.parent.mkdir(parents=True)
        self.encrypt({"PASSWORD": self.other})

        async with run_screen(self.root) as (app, pilot):
            await pilot.press("e", "g", "t")
            read_only = "./bin/backup rotate" in visible(app.screen)
            await pilot.press("s")
            self.assertTrue(self.other in visible(app.screen), "Read-only files should still allow show")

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
        address = "wan_ip_configuration.address_cidr"
        password = "TF_VAR_home_automation_password"
        description = "Address and prefix from your provider"
        (self.template.parent / "isp.yaml").write_text(f"""secrets:
  {address}:
    description: {description}
  ROUTER:
    description: Gateway
""")
        (self.encrypted.parent / "isp.enc.yaml").write_text("ROUTER: readable\n")
        self.template.write_text(f"secrets:\n  {password}: {{description: Home automation}}\n")

        def address_row():
            rows = visible(app.screen).splitlines()
            header = next(row for row in rows if row.lstrip().startswith("Name"))
            wan = next(row for row in rows if row.lstrip().startswith(address))
            router = next(row for row in rows if row.lstrip().startswith("ROUTER"))
            self.assertEqual(wan.index("Address"), router.index("Gateway"))
            self.assertEqual(wan.index("Address"), header.index("Desc"))
            self.assertEqual(wan.index("missing"), router.index("not encrypted"))
            self.assertEqual(wan.index("missing"), header.index("Value"))
            self.assertEqual(router.split(), ["ROUTER", "Gateway", "not", "encrypted"])
            return " ".join(wan.split())

        async with run_screen(self.root) as (app, pilot):
            narrow = address_row()
            await pilot.resize_terminal(120, 24)
            wide = address_row()
            await pilot.resize_terminal(80, 24)
            self.assertEqual(address_row(), narrow)

            await pilot.press("left", "down", "right")
            rows = visible(app.screen).splitlines()
            wifi = next(row for row in rows if row.lstrip().startswith(password))
            return {
                "narrow_ellipsis": narrow.endswith("… missing") and description not in narrow,
                "wide_description": wide == f"{address} {description} missing",
                "password_fits": " ".join(wifi.split()) == f"{password} Home automation missing",
            }

    @observes({
        "starts_blank": True,
        "replace_warning": True,
        "empty_unchanged": True,
        "replacement_saved": True,
    })
    async def test_replacement_starts_empty(self):
        self.describe("ACCOUNT", "MISSING")
        self.encrypt({"ACCOUNT": self.secret})
        original = self.encrypted.stat()

        async with run_screen(self.root) as (app, pilot):
            await pilot.press("e")
            blank = app.focused.value == ""
            question = " ".join(visible(app.screen).split())
            warning = "New value for ACCOUNT in network/wifi · Replaces the current value" in question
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

    @observes({
        "broken_template": True,
        "broken_template_save_refused": True,
        "readable_secret": True,
        "readable_secret_save_refused": True,
    })
    async def test_reload_shows_the_file_problem_instead_of_suggesting_a_retry(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("e", *"new")
            self.template.write_text("secrets: {ACCOUNT: {typo: Login}}")
            await pilot.press("enter")
            broken = str(app.screen.query_one("#message").content)

        self.describe("ACCOUNT")
        async with run_screen(self.root) as (app, pilot):
            await pilot.press("e", *"new")
            with self.encrypted.open("a") as output:
                output.write("PLAIN: typed-by-hand\n")
            await pilot.press("enter")
            warning = str(app.screen.query_one("#message").content)
            self.assertNotIn("typed-by-hand", warning)

            await pilot.press("t", "tab", *"Login", "ctrl+s")
            self.assertIn("Saved ACCOUNT", visible(app.screen))
        return {
            "broken_template": "typo" in broken and "Try again" not in broken,
            "broken_template_save_refused": broken.startswith("Nothing was saved. "),
            "readable_secret": "PLAIN is readable" in warning and "Try again" not in warning,
            "readable_secret_save_refused": warning.startswith("Nothing was saved. "),
        }

    @observes(["show", "edit", "save", "random", "template", "delete", "file removed"])
    async def test_changed_files_reload_immediately(self):
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.other})
        survivor = self.encrypted
        original = survivor.stat()

        self.template = self.template.with_name("dev.yaml")
        self.encrypted = self.encrypted.with_name("dev.enc.yaml")
        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        results = []
        async with run_screen(self.root) as (app, pilot):
            browser = app.screen
            files = browser.query_one("#files")
            entries = browser.query_one("#entries")
            for action, start, finish in (
                ("show", (), ("s",)),
                ("edit", (), ("e",)),
                ("save", ("e", "x"), ("enter",)),
                ("random", ("g",), ("y",)),
                ("template", ("t", *"EXTERNAL_TEMPLATE"), ("ctrl+s",)),
                ("delete", ("t", "ctrl+d"), ("y",)),
            ):
                if start:
                    await pilot.press(*start)
                    self.assertIn("network/dev", visible(app.screen), action)
                added = "EXTERNAL_" + action.upper()
                self.describe("ACCOUNT", added)
                await pilot.press(*finish)
                self.assertIs(app.screen, browser, action)
                self.assertEqual(files.highlighted_option.id, "network/dev", action)
                self.assertEqual(entries.highlighted_option.id, "ACCOUNT", action)
                text = visible(browser)
                self.assertIn(added, text, action)
                self.assertNotIn(self.secret, text)
                self.assertTrue(self.decrypt() == {"ACCOUNT": self.secret})
                notice = ("changed on disk", "loaded again", "nothing was saved")
                if all(part in text.lower() for part in notice):
                    results.append(action)

            self.template.unlink()
            self.encrypted.unlink()
            await pilot.press("e")
            self.assertIsNone(files.highlighted, "Reload selected network/wifi after network/dev disappeared")
            self.assertIsNone(entries.highlighted)
            self.assertNotIn("ACCOUNT", visible(browser))
            notice = str(browser.query_one("#message").content)
            self.assertIn("network/dev is gone", notice)
            self.assertIn("Select another file", notice)
            self.assertIn("press n", notice)
            for key in ("e", "g", "s", "t", "enter"):
                await pilot.press(key)
                self.assertIs(app.screen, browser, key)
                self.assertIsNone(files.highlighted, key)
                self.assertIsNone(entries.highlighted, key)
                self.assertEqual(str(browser.query_one("#message").content), notice, key)
                self.assertNotIn(self.other, visible(browser), key)

            await pilot.press("down", "right", "s")
            self.assertEqual(files.highlighted_option.id, "network/wifi")
            self.assertEqual(entries.highlighted_option.id, "ACCOUNT")
            self.assertIn(self.other, visible(browser))
            self.assertEqual(survivor.stat().st_ino, original.st_ino)
            self.assertEqual(survivor.stat().st_mtime_ns, original.st_mtime_ns)
            results.append("file removed")
        return results

    @observes({"empty_file": True, "new_entry": True})
    async def test_interrupted_new_entry_reopens_blank(self):
        results = {}
        for case, names in (("empty_file", ()), ("new_entry", ("OLD",))):
            self.describe(*names)
            async with run_screen(self.root) as (app, pilot):
                await pilot.press("t")
                if names:
                    await pilot.press("ctrl+n")
                await pilot.press(*"NEW", "tab", *"Login")

                self.describe("KEEP")
                await pilot.press("ctrl+s")
                self.assertIsNone(app.screen.query_one("#entries").highlighted, case)
                self.assertIn("Nothing was saved", visible(app.screen))
                await pilot.press("t")
                results[case] = app.screen.query_one("#name").value == ""
        return results

    @observes({"entry_gone": True, "file_gone": True, "last_file_gone": True, "quit": True})
    async def test_search_does_not_redirect_a_vanished_match(self):
        self.describe("ACCOUNT", "OLD")
        other = self.template.with_name("work.yaml")
        other.write_text("secrets: {ACCOUNT: {description: Login}}")
        async with run_screen(self.root) as (app, pilot):
            browser = app.screen
            files = browser.query_one("#files")
            entries = browser.query_one("#entries")
            message = browser.query_one("#message")

            self.describe("ACCOUNT")
            await pilot.press("/", *"old", "enter")
            self.assertEqual(files.highlighted_option.id, "network/wifi", "Search lost the original file")
            self.assertIsNone(entries.highlighted, "Search selected another entry after OLD disappeared")
            entry_gone = "OLD is gone" in str(message.content)

            self.template.unlink()
            await pilot.press("/", *"account", "enter")
            self.assertIsNone(files.highlighted, "Search switched files after network/wifi disappeared")
            self.assertIsNone(entries.highlighted, "Search selected ACCOUNT in the wrong file")
            file_gone = "network/wifi is gone" in str(message.content)

            await pilot.press("/", *"account", "enter")
            self.assertEqual(files.highlighted_option.id, "network/work", "New search missed the remaining file")
            self.assertEqual(entries.highlighted_option.id, "ACCOUNT", "New search missed ACCOUNT")

            other.unlink()
            await pilot.press("/", *"work", "enter")
            self.assertIsNone(files.highlighted, "Search kept a selection after the last file disappeared")
            self.assertIsNone(entries.highlighted, "Search kept an entry after the last file disappeared")
            last_file_gone = "network/work is gone" in str(message.content)
            await pilot.press("n")
            self.assertIn("Enter create", visible(app.screen))
            await pilot.press("escape", "q")

        return {
            "entry_gone": entry_gone,
            "file_gone": file_gone,
            "last_file_gone": last_file_gone,
            "quit": app.return_code == 0,
        }
