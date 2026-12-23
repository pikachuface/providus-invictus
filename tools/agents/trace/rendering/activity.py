from html import escape

from .items import event_item, value
from .links import title


NOTE = (
    "Presentation order only. Replay positions "
    "and timestamps alone cannot establish event order."
)


def items(explorer):
    for record in explorer.events:
        number = explorer.numbers[record["id"]]
        anchor = f"event-{number}"
        related = ""
        if "instruction" in record:
            related = (
                f'<a href="#instruction-{number}">Instructions</a>'
            )

        details = activity_details(record, explorer)
        yield event_item(explorer, record, anchor, details, related)


def activity_details(record, explorer):
    parts = []
    if "order" in record:
        order = record["order"]
        prior = explorer.records[order["after"]]
        link = explorer.event_link(prior, title(prior))
        parts.append(
            f"<p>After {link} · {escape(order['basis'])}</p>"
        )
    if "check" in record:
        parts.append(check_details(record["check"]))
    return "".join(parts)


def check_details(check):
    count = value(check["count"])
    if check["count"] == 0:
        count += " · No test coverage"
    return f"""
    <dl>
      <dt>Revision</dt><dd>{value(check['revision'])}</dd>
      <dt>Command</dt><dd><code>{value(check['command'])}</code></dd>
      <dt>Tests selected</dt><dd>{value(check['tests'])}</dd>
      <dt>Tests run</dt><dd>{count}</dd>
      <dt>Result</dt><dd>{value(check['result'])}</dd>
      <dt>Gaps</dt><dd>{value(check['gaps'])}</dd>
    </dl>"""
