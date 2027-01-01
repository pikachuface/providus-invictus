from rich.text import Text
from textual.app import App
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.screen import Screen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from adapters.files import discover, load
from execution.save import ReloadRequired, create, set_random, set_value, show, writable
from models.entries import SecretError
from views.feedback.errors import location
from views.screens.dialogs import Confirm, Prompt
from views.screens.template import Template


class Secrets(App):
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "secrets.tcss"

    def __init__(self, root):
        self.root = root
        super().__init__()

    def _handle_exception(self, error):
        # Textual normally renders tracebacks with locals after the screen closes.
        self._exception = error  # Let run_test re-raise the failure.
        self._exception_event.set()
        self._return_code = 1
        super().panic(Text(location(error)))

    def panic(self, *renderables):
        # The input driver can send its own traceback directly to panic.
        self._return_code = 1
        super().panic(Text("Terminal driver failure in Textual."))

    def get_default_screen(self):
        return Browser()


class Browser(Screen):
    AUTO_FOCUS = "#entries"

    def compose(self):
        yield Static("Secrets", classes="title")
        with Horizontal():
            self.files = OptionList(id="files", markup=False)
            yield self.files
            with Vertical():
                self.heading = Static(classes="heading")
                yield self.heading
                self.entries = OptionList(id="entries", markup=False)
                yield self.entries
        self.message = Static(markup=False, id="message")
        yield self.message
        yield Static("Enter details  e edit  g random  s show  t template  n new  / search  q quit",
                     classes="keys")

    def on_mount(self):
        self.reload()
        self.watch(self.entries, "virtual_size", self.resize_columns)

    def resize_columns(self):
        states = self.file.states if self.file else {}
        self.name_width = max(map(len, ("Name", *states)))
        value_width = max(map(len, ("Value", *states.values())))
        # Leave two cells for the details marker and one between each column.
        width = self.entries.scrollable_content_region.width
        self.description_width = max(1, width - self.name_width - value_width - 4)
        self.heading.update(self.columns("Name", "Description", "Value"))
        for option in self.entries.options:
            self.redraw(option.id)

    def columns(self, name, description, state, prefix="  "):
        label = Content(description).truncate(self.description_width, ellipsis=True, pad=True)
        return f"{prefix}{name:{self.name_width}} {label.plain} {state}"

    def reload(self, selected=None, entry=None, message=""):
        self.catalog = {}
        options = []
        for name in discover(self.app.root):
            try:
                file = load(self.app.root, name)
                self.catalog[name] = file
                mark = "✓" if file.ready else "✗"
            except SecretError as error:
                self.catalog[name] = error
                mark = "!"
            options.append(Option(f"{name:<15} {mark}", id=name))

        with self.files.prevent(OptionList.OptionHighlighted):
            self.files.set_options(options)
            if options:
                index = self.files.get_option_index(selected) if selected in self.catalog else 0
                self.files.highlighted = index
        self.open_file(entry)
        if message:
            self.message.update(message)

    def open_file(self, selected=None):
        self.expanded = self.shown = self.shown_value = None
        self.file = None
        self.entries.clear_options()
        option = self.files.highlighted_option
        if not option:
            self.message.update("Press n to create a template.")
            return
        file = self.catalog[option.id]
        if isinstance(file, SecretError):
            self.message.update(str(file))
            return

        self.file = file
        self.resize_columns()
        self.entries.add_options(Option(self.row(name), id=name) for name in file.states)
        index = self.entries.get_option_index(selected) if selected in file.states else 0
        self.entries.highlighted = index
        hint = file.template.get("description", "") if file.states else "Press t to add an entry."
        if file.read_only:
            hint = "Read-only. Use ./bin/backup rotate."
        self.message.update(hint)

    @property
    def entry(self):
        option = self.entries.highlighted_option
        return option.id if option else None

    def row(self, name):
        fields = self.file.entries.get(name, {})
        description = fields.get("description", "no template")
        expanded = name == self.expanded
        prefix = "▾ " if expanded else "  "
        row = self.columns(name, description, self.file.states[name], prefix)
        if expanded:
            row += f"\n    {description}"
            if fields.get("details"):
                row += "\n    " + fields["details"].rstrip().replace("\n", "\n    ")
            if "random_length" in fields:
                row += f"\n    Random password: {fields['random_length']} characters"
        if name == self.shown:
            row += "\n    " + self.shown_value
        return row

    def redraw(self, name):
        self.entries.replace_option_prompt(name, self.row(name))
        self.entries.refresh(layout=True)

    def hide(self):
        if self.shown:
            name = self.shown
            self.shown = self.shown_value = None
            self.redraw(name)

    def on_screen_suspend(self):
        self.hide()

    def on_option_list_option_highlighted(self, event):
        self.hide()
        if event.control is self.files:
            self.open_file()

    def on_option_list_option_selected(self, event):
        self.hide()
        if event.control is self.files:
            self.entries.focus()
            return
        previous = self.expanded
        self.expanded = None if previous == self.entry else self.entry
        if previous:
            self.redraw(previous)
        if self.expanded:
            self.redraw(self.expanded)

    def on_key(self, event):
        key = event.key
        was_shown = self.shown
        self.hide()
        try:
            if key == "q":
                self.app.exit()
            elif key == "left":
                self.files.focus()
            elif key == "right":
                self.entries.focus()
            elif key == "n":
                self.app.push_screen(Prompt("New file · e.g. network/wifi"), self.new_file)
            elif key == "slash":
                self.app.push_screen(Prompt("Search files, names and descriptions"), self.search)
            elif self.file and key in ("e", "t", "g"):
                writable(self.file)
                self.edit(key)
            elif key == "s" and self.entry and not was_shown:
                value = show(self.file, self.entry)
                if value:
                    self.shown = self.entry
                    self.shown_value = value
                    self.redraw(self.entry)
        except ReloadRequired as error:
            self.reload(self.file.name, self.entry, str(error))
        except SecretError as error:
            self.message.update(str(error))

    def edit(self, key):
        if key == "t":
            self.app.push_screen(Template(self.file, self.entry), self.after_template)
        elif self.entry and key == "e":
            question = f"New value for {self.entry}"
            if show(self.file, self.entry):
                question += " · Replaces the current value"
            self.app.push_screen(Prompt(question, password=True), self.after_value)
        elif self.entry and self.file.states[self.entry] not in ("missing", "empty"):
            self.app.push_screen(Confirm(f"Replace the value of {self.entry}?"), self.after_random)
        elif self.entry:
            self.after_random(True)

    def after_template(self, result):
        if result:
            entry, message = result
            self.reload(self.file.name, entry, message)

    def after_value(self, value):
        if isinstance(value, SecretError):
            self.message.update(str(value))
        elif value:
            self.change_value(set_value, value)

    def after_random(self, confirmed):
        if confirmed:
            self.change_value(set_random)

    def change_value(self, operation, *args):
        message = ""
        try:
            operation(self.file, self.entry, *args)
        except SecretError as error:
            message = str(error)
        self.reload(self.file.name, self.entry, message)

    def new_file(self, name):
        if name is None:
            return
        try:
            create(self.app.root, name)
        except ReloadRequired as error:
            self.reload(name, message=str(error))
        except SecretError as error:
            self.message.update(str(error))
        else:
            self.reload(name)
            self.entries.focus()

    def search(self, query):
        if not query:
            return
        for name, file in self.catalog.items():
            if isinstance(file, SecretError):
                continue
            for entry in file.states or [None]:
                description = file.entries.get(entry, {}).get("description", "")
                if query.casefold() in f"{name} {entry or ''} {description}".casefold():
                    self.reload(name, entry)
                    self.entries.focus()
                    return
        self.message.update("No match.")
