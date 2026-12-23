from html import escape

from .links import title
from .sources import locator, position, preview, record_description


def value(item):
    return "Unknown" if item is None else escape(str(item))


def event_item(explorer, record, anchor, details, related):
    session = record["session"]
    name = escape(explorer.sessions[session]["name"])
    heading = escape(title(record))
    label = f"<strong>{heading}</strong>"
    if explorer.titles[session, title(record)] > 1:
        hint = locator(record)
        if record["line"] is None:
            hint = escape(record["id"])
        label += f"<small>{hint}</small>"
    label += f"<small>{name}</small>"

    links = list(explorer.changes[record["id"]])
    if related:
        links.insert(0, related)

    same = explorer.origins[record["origin"]]
    for other in same:
        if other is not record:
            text = "Same origin · " + title(other)
            links.append(explorer.event_link(other, text))

    return anchor, label, f"""
            <h3 id="{anchor}-title">{heading}</h3>
            <p>Recorded in <a href="#{explorer.agents[session]}">
            {name}</a> · {position(record)}</p>
            {details}
            {preview(record)}
            {record_description(record)}
            <div class="source">
              <a id="{anchor}-open" href="#{anchor}-open"
                 data-source="{explorer.source(record)}"
                 aria-labelledby="{anchor}-open {anchor}-title"
                 aria-haspopup="dialog">Open source</a>
              {escape(record['provenance'])} ·
              {escape(record['disclosure'])}
            </div>
            <div class="related">{' · '.join(links)}</div>"""
