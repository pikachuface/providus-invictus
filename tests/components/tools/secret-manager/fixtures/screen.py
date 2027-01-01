from contextlib import asynccontextmanager


@asynccontextmanager
async def run_screen(root):
    from command import application

    app = application(root)
    async with app.run_test(size=(80, 24)) as pilot:
        yield app, pilot
    # Pilot shutdown leaves the status unset unless the app explicitly exited.
    if app.return_code not in (None, 0):
        raise AssertionError(f"Secret manager exited with status {app.return_code}")


def visible(screen):
    from textual.widgets import Input, OptionList, Static

    lines = []
    for widget in screen.query("Input, OptionList, Static"):
        if isinstance(widget, (Input, Static, OptionList)):
            lines.extend(widget.render_line(y).text for y in range(widget.size.height))
    return "\n".join(lines)
