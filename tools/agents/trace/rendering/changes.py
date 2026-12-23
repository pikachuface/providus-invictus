from html import escape

from ..evidence.diffs import diff_rows
from .sources import preview, record_description


SHORT_REVISION = 10


def render_changes(changes, explorer):
    navigation = []
    articles = []
    for index, change in enumerate(changes, 1):
        anchor = f"change-{index}"
        navigation.append(change_link(change, anchor))
        cards = evidence_cards(change["links"], anchor, explorer)
        articles.append(change_view(change, anchor, cards))
    return "".join(navigation), "".join(articles)


def change_link(change, anchor):
    path = escape(change["path"].split("/")[-1])
    revision = escape(change["revision"][:SHORT_REVISION])
    return f"""
    <a href="#{anchor}">
      <strong>{escape(change['title'])}</strong>
      <code>{path} · {revision}</code>
    </a>"""


def change_view(change, anchor, cards):
    side = escape(change["side"])
    revision = escape(change["revision"])
    parent = escape(change["parent"])
    account = "".join(cards) or "<p>No linked evidence.</p>"
    return f"""
    <article id="{anchor}" data-view="changes" hidden>
      <h2 tabindex="-1">{escape(change['title'])}</h2>
      <p class="path"><code>{escape(change['path'])}</code></p>
      <div class="comparison">
        <section class="patch">
          <div class="row">
            <h3>Diff</h3>
            <code>{side} line {int(change['line'])}</code>
            <label><input type="checkbox" checked> Wrap lines</label>
          </div>
          <details>
            <summary><code>{parent[:SHORT_REVISION]}</code>
            to <code>{revision[:SHORT_REVISION]}</code></summary>
            Parent <code>{parent}</code><br>
            Revision <code>{revision}</code>
          </details>
          <pre tabindex="0" aria-label="Unified diff"><code>{
              diff_lines(change)
          }</code></pre>
        </section>
        <section class="account">
          <h3>Linked evidence</h3>
          {account}
        </section>
      </div>
    </article>"""


def diff_lines(change):
    rows = []
    for line, old, new in diff_rows(change["diff"]):
        if line.startswith("@@"):
            rows.append(f'<span class="hunk">{escape(line)}</span>')
            continue

        kind = {"+": "add", "-": "remove"}.get(line[:1], "")
        number = old if change["side"] == "old" else new
        if kind and number == change["line"]:
            kind += " target"
        rows.append(
            f'<span class="{kind}">'
            f'<i>{old or ""}</i><i>{new or ""}</i>'
            f"<b>{escape(line)}</b></span>"
        )
    return "\n".join(rows)


def evidence_cards(links, anchor, explorer):
    groups = {}
    for number, link in enumerate(links, 1):
        record = explorer.records[link["observation"]]
        entry = evidence(
            link, record, explorer, f"{anchor}-link-{number}"
        )
        group = groups.setdefault(record["origin"], [])
        if record["id"] == record["origin"]:
            group.insert(0, entry)
        else:
            group.append(entry)

    cards = []
    for first, *others in groups.values():
        extra = ""
        if others:
            extra = f"""
            <details>
              <summary>Same origin · {len(others)} more</summary>
              {''.join(others)}
            </details>"""
        cards.append(
            f'<section class="card">{first}{extra}</section>'
        )
    return cards


def evidence(link, record, explorer, anchor):
    session = explorer.sessions[record["session"]]
    source = explorer.source(record)
    event = explorer.event_link(record, "Activity")
    relationship = {
        "reviewed": "Reviewed association",
        "explicit": "Explicit reference",
        "unknown": "Unknown relationship",
    }[link["relationship"]]
    relationship += " · Review by " + escape(link["reviewer"])
    caveat = escape(link["uncertainty"] or "")
    return f"""
    <div>
      <h4 id="{anchor}-label">{escape(link['label'])}</h4>
      <p>Recorded in {escape(session['name'])}</p>
      {preview(record)}
      {record_description(record)}
      <div class="source">
        <a href="#{anchor}" data-source="{source}" id="{anchor}"
           aria-haspopup="dialog"
           aria-labelledby="{anchor} {anchor}-label">
          Open source</a>
        {event}
        <span>{escape(record['provenance'])} ·
        {escape(record['disclosure'])}</span>
      </div>
      <p class="relation">{relationship}</p>
      <p>{caveat}</p>
    </div>"""
