def visible(screen):
    from textual.widgets import OptionList, Static

    lines = []
    for widget in screen.query("OptionList, Static"):
        if isinstance(widget, (Static, OptionList)):
            lines.extend(widget.render_line(y).text for y in range(widget.size.height))
    return "\n".join(lines)
