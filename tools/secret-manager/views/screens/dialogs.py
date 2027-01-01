from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from models.entries import SecretError, single_line


class ValueInput(Input):
    def on_paste(self, event):
        # Input would silently keep just the first line of a terminal paste.
        try:
            single_line(event.text)
        except SecretError as error:
            event.prevent_default()
            event.stop()
            self.screen.dismiss(error)


class Prompt(ModalScreen):
    BINDINGS = [("escape", "dismiss", "Cancel")]

    def __init__(self, question, *, password=False):
        super().__init__()
        self.question = question
        self.password = password

    def compose(self):
        with Vertical():
            yield Static(self.question, markup=False)
            yield ValueInput(password=True) if self.password else Input()
            yield Static("Enter save    Esc cancel")

    def on_input_submitted(self, event):
        self.dismiss(event.value)


class Confirm(ModalScreen):
    BINDINGS = [
        ("y", "dismiss(True)", "Yes"),
        ("n,escape", "dismiss(False)", "No"),
    ]

    def __init__(self, question):
        super().__init__()
        self.question = question

    def compose(self):
        with Vertical():
            yield Static(self.question, markup=False)
            yield Static("y yes    n no")
