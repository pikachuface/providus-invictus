"""Cross-reference selected records without inferring new links."""

from collections import Counter, defaultdict
from html import escape

from .sources import locator, position, preview, record_description


INSTRUCTIONS = {
    "sent": "Sent assignment",
    "received": "Received prompt",
    "historical brief": "Historical brief",
    "source convention": "Source convention",
    "reconstruction": "Later reconstruction",
}
CHECKS = {
    "claim": "Reported result",
    "output": "Observed output",
    "review": "Reviewer conclusion",
    "rerun": "Independent rerun",
}


def value(item):
    return "Unknown" if item is None else escape(str(item))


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


def settings(label, data, source=None):
    basis = source or escape(data.get("basis", ""))
    return f"""
    <dt>{label}</dt>
    <dd>Model · {value(data.get('model'))}
    · Effort · {value(data.get('effort'))}
    <small>{basis}</small></dd>"""


def usage_sample(sample):
    counted = sample["counted"]
    amount = "Unattributed"
    if counted is not None:
        amount = f"{value(counted)} tokens"
    return f"""
    <strong>{amount}</strong> · {escape(sample['reason'])}
    <p>{escape(sample['basis'])}</p>
    <small>Cumulative · {value(sample['total'])}
    · Last · {value(sample['last'])}</small>"""


def title(record):
    labels = []
    if "instruction" in record:
        labels.append(INSTRUCTIONS[record["instruction"]])
    if "check" in record:
        labels.append(CHECKS[record["check"]["type"]])
    return " · ".join(labels) or record["kind"]


class Explorer:
    def __init__(self, report):
        self.sessions = {s["id"]: s for s in report["sessions"]}
        self.agents = {
            key: f"agent-{i}"
            for i, key in enumerate(self.sessions, 1)
        }
        self.records = {r["id"]: r for r in report["observations"]}
        self.numbers = {
            key: i for i, key in enumerate(self.records, 1)
        }
        self.events = []
        self.by_session = defaultdict(list)
        self.origins = defaultdict(list)
        for record in self.records.values():
            self.by_session[record["session"]].append(record)
            self.origins[record["origin"]].append(record)
            if "turn" not in record and "usage" not in record:
                self.events.append(record)

        self.titles = Counter(
            (r["session"], title(r)) for r in self.events
        )
        self.changes = defaultdict(list)
        for i, change in enumerate(report["changes"], 1):
            label = escape(change["title"])
            for link in change["links"]:
                self.changes[link["observation"]].append(
                    f'<a href="#change-{i}">{label}</a>'
                )

    def source(self, record):
        return f"source-{self.numbers[record['id']]}"

    def event_link(self, record, label):
        number = self.numbers[record["id"]]
        return f'<a href="#event-{number}">{escape(label)}</a>'

    def render(self):
        indexes = []
        pages = []
        views = [
            ("agents", "Settings and usage cover selected records "
             "only. Missing measurements do not mean zero usage.",
             self.agent_items()),
            ("activity", "Presentation order only. Replay positions "
             "and timestamps alone cannot establish event order.",
             self.event_items(False)),
            ("instructions", "Compare sent and received text. A user "
             "message alone cannot establish human authorship.",
             self.event_items(True)),
        ]
        for name, note, items in views:
            links = []
            entries = []
            for anchor, label, content in items:
                links.append(f'<a href="#{anchor}">{label}</a>')
                entries.append(f"""
                <section id="{anchor}" class="entry" tabindex="-1">
                  {content}
                </section>""")

            indexes.append(f"""
            <div class="list" id="{name}-list" hidden>
              {''.join(links)}
            </div>""")
            body = "".join(entries) or "<p>No selected records.</p>"
            pages.append(f"""
            <article id="{name}" data-view="{name}" hidden>
              <h2 tabindex="-1">{name.title()}</h2>
              <p class="note">{note}</p>
              {body}
            </article>""")
        return "".join(indexes), "".join(pages)

    def agent_items(self):
        children = defaultdict(list)
        for agent in self.sessions.values():
            children[agent["parent"]].append(agent)

        def branch(parent, depth):
            for agent in children[parent]:
                key = agent["id"]
                name = escape(agent["name"])
                label = "└ " * depth + name
                yield self.agents[key], label, self.agent(agent)
                yield from branch(key, depth + 1)

        return branch(None, 0)

    def agent(self, agent):
        key = agent["id"]
        parent = agent["parent"]
        relation = "Root session"
        if parent:
            name = escape(self.sessions[parent]["name"])
            link = f'<a href="#{self.agents[parent]}">{name}</a>'
            relation = f"Child of {link}"

        turns = []
        usage = []
        events = []
        for record in self.by_session[key]:
            number = self.numbers[record["id"]]
            provenance = escape(record["provenance"])
            if "turn" in record:
                source = f"{position(record)} · {provenance}"
                row = settings(
                    "Observed turn", record["turn"], source
                )
                turns.append(f'<dl id="event-{number}">{row}</dl>')
            elif "usage" in record:
                usage.append(f"""
                <div id="event-{number}">
                  {usage_sample(record['usage'])}
                  <small>{position(record)} · {provenance}</small>
                </div>""")
            else:
                events.append(self.event_link(record, title(record)))

        return f"""
        <h3>{escape(agent['name'])}</h3>
        <p>{relation} · {escape(agent['mapping'])}</p>
        <p>Coverage · {escape(agent['coverage'])}</p>
        <small>Session {escape(key)} ·
        Thread {escape(agent['thread'])}</small>
        <dl>{settings('Requested', agent.get('requested', {}))}
        {settings('Configured', agent.get('configured', {}))}</dl>
        {''.join(turns) or '<p>Observed turn · Unknown</p>'}
        <h4>Token usage</h4>
        {''.join(usage) or '<p>No selected measurements.</p>'}
        <h4>Activity</h4>
        {' · '.join(events) or 'No selected activity.'}"""

    def event_items(self, instructions):
        for record in self.events:
            if instructions and "instruction" not in record:
                continue
            number = self.numbers[record["id"]]
            prefix = "instruction" if instructions else "event"
            anchor = f"{prefix}-{number}"
            session = record["session"]
            name = escape(self.sessions[session]["name"])
            heading = escape(title(record))
            label = f"<strong>{heading}</strong>"
            if self.titles[session, title(record)] > 1:
                hint = locator(record)
                if record["line"] is None:
                    hint = escape(record["id"])
                label += f"<small>{hint}</small>"
            label += f"<small>{name}</small>"
            links = list(self.changes[record["id"]])
            if instructions:
                links.insert(0, self.event_link(record, "Activity"))
            elif "instruction" in record:
                links.insert(0, f'<a href="#instruction-{number}">'
                             'Instructions</a>')

            same = self.origins[record["origin"]]
            for other in same:
                if other is not record:
                    text = "Same origin · " + title(other)
                    links.append(self.event_link(other, text))

            yield anchor, label, f"""
            <h3 id="{anchor}-title">{heading}</h3>
            <p>Recorded in <a href="#{self.agents[session]}">
            {name}</a> · {position(record)}</p>
            {self.details(record, instructions)}
            {preview(record)}
            {record_description(record)}
            <div class="source">
              <a id="{anchor}-open" href="#{anchor}-open"
                 data-source="{self.source(record)}"
                 aria-labelledby="{anchor}-open {anchor}-title"
                 aria-haspopup="dialog">Open source</a>
              {escape(record['provenance'])} ·
              {escape(record['disclosure'])}
            </div>
            <div class="related">{' · '.join(links)}</div>"""

    def details(self, record, instructions):
        if instructions and "convention" in record:
            source = record["convention"]
            return f"""
            <p>Convention · <code>{escape(source['path'])}</code>
            at <code>{escape(source['revision'])}</code></p>
            <details><summary>Matching passage</summary>
            <blockquote>{escape(source['passage'])}</blockquote>
            </details>"""
        if instructions:
            return ""

        parts = []
        if "order" in record:
            order = record["order"]
            prior = self.records[order["after"]]
            link = self.event_link(prior, title(prior))
            parts.append(f"<p>After {link} · "
                         f"{escape(order['basis'])}</p>")
        if "check" in record:
            parts.append(check_details(record["check"]))
        return "".join(parts)
