def visible(screen):
    from textual.widgets import Input, OptionList, Static

    lines = []
    for widget in screen.query("Input, OptionList, Static"):
        if isinstance(widget, (Input, Static, OptionList)):
            lines.extend(widget.render_line(y).text for y in range(widget.size.height))
    return "\n".join(lines)
