from html import escape

from .items import event_item


NOTE = (
    "Compare sent and received text. A user "
    "message alone cannot establish human authorship."
)


def items(explorer):
    for record in explorer.events:
        if "instruction" not in record:
            continue

        number = explorer.numbers[record["id"]]
        anchor = f"instruction-{number}"
        related = explorer.event_link(record, "Activity")
        details = convention_details(record)
        yield event_item(explorer, record, anchor, details, related)


def convention_details(record):
    if "convention" not in record:
        return ""

    source = record["convention"]
    return f"""
            <p>Convention · <code>{escape(source['path'])}</code>
            at <code>{escape(source['revision'])}</code></p>
            <details><summary>Matching passage</summary>
            <blockquote>{escape(source['passage'])}</blockquote>
            </details>"""
