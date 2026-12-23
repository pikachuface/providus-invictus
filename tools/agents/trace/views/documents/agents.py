from collections import defaultdict
from html import escape

from .items import value
from .links import title
from .sources import position


NOTE = (
    "Settings and usage cover selected records "
    "only. Missing measurements do not mean zero usage."
)


def items(explorer):
    children = defaultdict(list)
    for agent in explorer.sessions.values():
        children[agent["parent"]].append(agent)

    def branch(parent, depth):
        for agent in children[parent]:
            key = agent["id"]
            name = escape(agent["name"])
            label = "└ " * depth + name
            details = agent_details(agent, explorer)
            yield explorer.agents[key], label, details
            yield from branch(key, depth + 1)

    return branch(None, 0)


def agent_details(agent, explorer):
    key = agent["id"]
    parent = agent["parent"]
    relation = "Root session"
    if parent:
        name = escape(explorer.sessions[parent]["name"])
        link = f'<a href="#{explorer.agents[parent]}">{name}</a>'
        relation = f"Child of {link}"

    turns = []
    usage = []
    events = []
    for record in explorer.by_session[key]:
        number = explorer.numbers[record["id"]]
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
            events.append(explorer.event_link(record, title(record)))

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
