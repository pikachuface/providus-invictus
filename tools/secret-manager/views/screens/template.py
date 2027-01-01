from textual import on
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Input, Static, TextArea

from execution.save import PartialSave, ReloadRequired, delete_entry, save_template_entry
from models.entries import SecretError
from views.screens.dialogs import Confirm


# A completed deletion starts a fresh list. None keeps an interrupted new entry unselected.
FIRST_ROW = 0


class Template(Screen):
    BINDINGS = [
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+n", "new", "New", priority=True),
        Binding("ctrl+d", "delete", "Delete", priority=True),
        Binding("escape", "dismiss", "Back", priority=True),
    ]

    def __init__(self, file, previous):
        super().__init__()
        self.file = file
        self.previous = previous

    def compose(self):
        fields = self.file.entries.get(self.previous, {})
        yield Static(f"Template entry · {self.file.name}", classes="title", markup=False)
        yield Static("Templates are public and not encrypted. Never enter a secret here.")
        for label, field, value in (
            ("Name", "name", self.previous or ""),
            ("Description", "description", fields.get("description", "")),
            ("Random length", "length", str(fields.get("random_length", ""))),
        ):
            with Horizontal():
                yield Static(label)
                yield Input(value, id=field)
        with Horizontal(id="details"):
            yield Static("Details")
            yield TextArea(fields.get("details", ""))
        yield Static(id="error", markup=False)
        yield Static("Ctrl+S save    Ctrl+N new entry    Ctrl+D delete    Esc back", classes="keys")

    @on(Input.Changed)
    @on(TextArea.Changed)
    def clear_error(self):
        self.query_one("#error", Static).update("")

    def action_new(self):
        self.previous = None
        for field in self.query(Input):
            field.value = ""
        self.query_one(TextArea).text = ""
        self.clear_error()
        self.query_one("#name").focus()

    def action_save(self):
        name = self.query_one("#name", Input).value
        fields = {"description": self.query_one("#description", Input).value}
        length = self.query_one("#length", Input).value
        details = self.query_one(TextArea).text
        if length:
            try:
                fields["random_length"] = int(length)
            except ValueError:
                self.query_one("#error", Static).update("Use a positive integer for random length.")
                return
        if details:
            fields["details"] = details
        try:
            message = save_template_entry(self.file, name, fields, self.previous)
        except PartialSave as error:
            self.dismiss((name, str(error)))
        except ReloadRequired as error:
            self.dismiss((self.previous, str(error)))
        except SecretError as error:
            self.query_one("#error", Static).update(str(error))
        else:
            self.dismiss((name, message))

    def action_delete(self):
        self.clear_error()
        if self.previous:
            question = Confirm(f"Delete {self.previous} and its value from {self.file.name}?")
            self.app.push_screen(question, self.delete_if_confirmed)

    def delete_if_confirmed(self, confirmed):
        if confirmed:
            try:
                message = delete_entry(self.file, self.previous)
            except SecretError as error:
                self.dismiss((self.previous, str(error)))
            else:
                self.dismiss((FIRST_ROW, message))
