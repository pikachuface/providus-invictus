from functools import partial
from textwrap import fill

from rich.text import Text
from textual.app import App
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.screen import Screen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option, OptionDoesNotExist

from adapters.files import discover, load
from execution.save import ReloadRequired, create, read_value, require_writable, set_random, set_value
from models.entries import SecretError
from views.feedback.errors import location
from views.screens.dialogs import Confirm, Prompt
from views.screens.template import FIRST_ROW, Template


def select(option_list, requested):
    # A name must match exactly or the next key could edit a different row.
    # FIRST_ROW starts a fresh list. None leaves it unselected.
    if isinstance(requested, str):
        try:
            requested = option_list.get_option_index(requested)
        except OptionDoesNotExist:
            requested = None
    option_list.highlighted = requested


class Secrets(App):
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "secrets.tcss"

    def __init__(self, root):
        self.root = root
        super().__init__()

    def _handle_exception(self, error):
        # Textual normally renders tracebacks with locals after the screen closes.
        self.exit(return_code=1, message=Text(location(error)))

    def panic(self, *renderables):
        # The input driver can send its own traceback directly to panic.
        self.exit(return_code=1, message=Text("Terminal driver failure in Textual."))

    def get_default_screen(self):
        return Browser()


class Browser(Screen):
    # Textual finds on_ methods by name. When a screen calls dismiss(result),
    # Textual passes that result to the callback supplied to push_screen.
    AUTO_FOCUS = "#entries"
    # These bindings wait for an earlier arrow key to move the selection.
    # Handling them in on_key could act on the old row.
    ENTRY_KEYS = ("e", "g", "s", "t")
    BINDINGS = [(key, f"entry('{key}')", "") for key in ENTRY_KEYS]

    def compose(self):
        yield Static("Secrets", classes="title")
        with Horizontal():
            self.file_list = OptionList(id="files", markup=False)
            yield self.file_list
            with Vertical():
                self.heading = Static(classes="heading")
                yield self.heading
                self.entry_list = OptionList(id="entries", markup=False)
                yield self.entry_list
        self.message = Static(markup=False, id="message")
        yield self.message
        yield Static(
            "←/→ lists  ↑/↓ move  Enter details  e edit  g random  s show  t template\n"
            "n new file  / search  q quit    ✓ ready  ✗ incomplete  ! error",
            classes="keys",
        )

    def on_mount(self):
        # watch() calls its callback at once, so set the values the callbacks read first.
        self.file = self.expanded = self.shown = self.shown_value = None
        self.hint = ""

        # A queued OptionHighlighted message can arrive after the next key.
        self.watch(self.file_list, "highlighted", self.open_file)
        self.watch(self.entry_list, "highlighted", self.clear_feedback)
        self.reload()
        # The list gets its new width after the screen's resize event, so watch the list.
        self.watch(self.entry_list, "virtual_size", self.resize_columns)

    def resize_columns(self):
        states = self.file.states if self.file else {}
        self.name_width = max(map(len, ("Name", *states)))
        value_width = max(map(len, ("Value", *states.values())))
        # Leave two cells for the details marker and one between each column.
        width = self.entry_list.scrollable_content_region.width
        self.description_width = max(1, width - self.name_width - value_width - 4)
        self.heading.update(self.columns("Name", "Description", "Value"))
        for option in self.entry_list.options:
            self.redraw(option.id)

    def columns(self, name, description, state, prefix="  "):
        label = Content(description).truncate(self.description_width, ellipsis=True, pad=True)
        return f"{prefix}{name:{self.name_width}} {label.plain} {state}"

    def reload(self, file_name=FIRST_ROW, entry=FIRST_ROW, message=""):
        self.catalog = {}
        options = []
        for name in discover(self.app.root):
            try:
                file = load(self.app.root, name)
                self.catalog[name] = file
                if file.ready:
                    mark = "✓"
                else:
                    mark = "!" if file.readable_warning else "✗"
            except SecretError as error:
                self.catalog[name] = error
                mark = "!"
            options.append(Option(f"{mark} {name}", id=name))

        self.file_list.set_options(options)
        select(self.file_list, file_name)
        select(self.entry_list, entry)
        if isinstance(file_name, str) and self.file_list.highlighted is None:
            self.file_list.focus()
            message = f"{file_name} is gone. Select another file or press n to create one."
            self.hint = message
        elif isinstance(message, ReloadRequired) and (self.file is None or self.file.readable_warning):
            message = f"Nothing was saved. {self.hint}"
        elif isinstance(entry, str) and self.file and self.selected_entry is None:
            message = (
                f"{file_name} changed on disk and was loaded again. Nothing was saved. "
                f"{entry} is gone. Select an entry or press t to add one."
            )
        if message:
            self.message.update(str(message))

    def open_file(self):
        self.expanded = self.shown = self.shown_value = None
        self.file = None
        self.entry_list.clear_options()
        option = self.file_list.highlighted_option
        if not option:
            self.hint = "Press n to create a template."
        elif isinstance(self.catalog[option.id], SecretError):
            self.hint = str(self.catalog[option.id])
        else:
            self.file = self.catalog[option.id]
            self.resize_columns()
            self.entry_list.add_options(Option(self.row(name), id=name) for name in self.file.states)
            select(self.entry_list, FIRST_ROW)
            self.hint = self.file.template.get("description", "")
            if self.file.readable_warning:
                self.hint = self.file.readable_warning
            elif self.file.read_only:
                self.hint = f"Read-only. Use ./bin/backup rotate. {self.hint}".rstrip()
            elif not self.file.states:
                self.hint = "Press t to add an entry."
        self.message.update(self.hint)

    @property
    def selected_entry(self):
        option = self.entry_list.highlighted_option
        return option.id if option else None

    def row(self, name):
        fields = self.file.entries.get(name, {})
        description = fields.get("description", "no template")
        expanded = name == self.expanded
        prefix = "▾ " if expanded else "  "
        row = self.columns(name, description, self.file.states[name], prefix)
        if expanded:
            width = max(5, self.entry_list.scrollable_content_region.width)
            for line in [description, *fields.get("details", "").rstrip().splitlines()]:
                row += "\n" + fill(line, width, initial_indent="    ", subsequent_indent="    ")
            if "random_length" in fields:
                row += f"\n    Random password: {fields['random_length']} characters"
        if name == self.shown:
            row += "\n    " + self.shown_value
        return row

    def redraw(self, name):
        self.entry_list.replace_option_prompt(name, self.row(name))
        self.entry_list.refresh(layout=True)

    def hide(self):
        if self.shown:
            name = self.shown
            self.shown = self.shown_value = None
            self.redraw(name)

    def on_screen_suspend(self):
        self.hide()

    def clear_feedback(self):
        self.hide()
        self.message.update(self.hint)

    def on_option_list_option_selected(self, event):
        self.clear_feedback()
        if event.control is self.file_list:
            self.entry_list.focus()
            return
        previous = self.expanded
        self.expanded = None if previous == self.selected_entry else self.selected_entry
        if previous:
            self.redraw(previous)
        if self.expanded:
            self.redraw(self.expanded)

    def on_key(self, event):
        key = event.key
        if key in self.ENTRY_KEYS or key == "enter":
            return
        self.clear_feedback()
        if key == "q":
            self.app.exit()
        elif key == "left":
            self.file_list.focus()
        elif key == "right":
            self.entry_list.focus()
        elif key == "n":
            self.app.push_screen(Prompt("New file · e.g. network/wifi", "create"), self.new_file)
        elif key == "slash":
            self.app.push_screen(Prompt("Search files, names and descriptions", "search"), self.search)

    def action_entry(self, key):
        # Keep the question and its answer on the same row even if the selection moves.
        file, entry = self.file, self.selected_entry
        if file is None or (entry is None and key != "t"):
            return
        was_shown = self.shown
        self.clear_feedback()
        try:
            if key != "s":
                require_writable(file)
            if key == "t":
                self.open_template_form(file, entry)
            elif key == "e":
                self.ask_new_value(file, entry)
            elif key == "g":
                self.ask_random_password(file, entry)
            elif key == "s" and not was_shown:
                self.show_value(file, entry)
        except ReloadRequired as error:
            self.reload(file.name, entry, error)
        except SecretError as error:
            self.message.update(str(error))

    def show_value(self, file, entry):
        value = read_value(file, entry)
        if not value:
            self.message.update(f"{entry} has no value yet. Press e to enter one.")
            return
        self.shown = entry
        self.shown_value = value
        self.redraw(entry)

    def open_template_form(self, file, entry):
        self.app.push_screen(Template(file, entry), partial(self.after_template, file))

    def ask_new_value(self, file, entry):
        question = f"New value for {entry} in {file.name}"
        # Catch a changed file, a missing key or a multiline value before asking for input.
        if read_value(file, entry):
            question += " · Replaces the current value"
        prompt = Prompt(question, "save", password=True)
        self.app.push_screen(prompt, partial(self.after_value, file, entry))

    def ask_random_password(self, file, entry):
        if file.states[entry] in ("missing", "empty"):
            self.change_value(file, entry, set_random)
        else:
            question = Confirm(f"Replace the value of {entry} in {file.name}?")
            self.app.push_screen(question, partial(self.after_random, file, entry))

    def after_template(self, file, result):
        if result:
            entry, message = result
            self.reload(file.name, entry, message)

    def after_value(self, file, entry, value):
        # A multiline paste makes the prompt return an error in place of the value.
        if isinstance(value, SecretError):
            self.message.update(str(value))
        elif value:
            self.change_value(file, entry, set_value, value)

    def after_random(self, file, entry, confirmed):
        if confirmed:
            self.change_value(file, entry, set_random)

    def change_value(self, file, entry, operation, *args):
        try:
            message = operation(file, entry, *args)
        except SecretError as error:
            message = error
        self.reload(file.name, entry, message)

    def new_file(self, name):
        if name is None:
            return
        try:
            message = create(self.app.root, name)
        except ReloadRequired as error:
            self.reload(name, message=error)
        except SecretError as error:
            self.message.update(str(error))
        else:
            self.entry_list.focus()
            self.reload(name, message=message)

    def search(self, query):
        if not query:
            return
        for name, file in self.catalog.items():
            if query.casefold() in name.casefold():
                self.entry_list.focus()
                self.reload(name)
                return
            if isinstance(file, SecretError):
                continue
            for entry in file.states:
                description = file.entries.get(entry, {}).get("description", "")
                if query.casefold() in f"{entry} {description}".casefold():
                    self.entry_list.focus()
                    self.reload(name, entry)
                    return
        self.message.update("No match.")
