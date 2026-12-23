from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
from string import Template

from .changes import diff_rows


ASSETS = Path(__file__).parent
SHORT_REVISION = 10
PREVIEW_LENGTH = 200


def render_report(report: dict) -> str:
    """Render a validated, reviewed case for offline use."""
    sessions = {s["id"]: s for s in report["sessions"]}
    records = {r["id"]: r for r in report["observations"]}

    # Keep one copy of each linked source across all related diffs.
    sources = {}
    navigation = []
    changes = []
    for index, change in enumerate(report["changes"], 1):
        anchor = f"change-{index}"
        navigation.append(change_link(change, anchor))
        cards = evidence_cards(
            change["links"], anchor, records, sessions, sources
        )
        changes.append(change_view(change, anchor, cards))

    dialogs = []
    for key, source in sources.items():
        record = records[key]
        session = sessions[record["session"]]
        dialogs.append(source_dialog(source, record, session))

    style = (ASSETS / "report.css").read_text("utf-8")
    script = (ASSETS / "report.js").read_text("utf-8")
    template = Template((ASSETS / "report.html").read_text("utf-8"))
    return template.substitute(
        style=style,
        script=script,
        style_hash=asset_hash(style),
        script_hash=asset_hash(script),
        title=escape(report["title"]),
        repository=escape(report["repository"]),
        base=escape(report["base"][:SHORT_REVISION]),
        head=escape(report["head"][:SHORT_REVISION]),
        coverage=coverage(report, sessions),
        navigation="".join(navigation),
        changes="".join(changes),
        dialogs="".join(dialogs),
    )


def asset_hash(text):
    digest = sha256(text.encode("utf-8")).digest()
    return b64encode(digest).decode("ascii")


def coverage(report, sessions):
    notes = "".join(
        f"<li>{escape(note)}</li>" for note in report["limitations"]
    )
    rows = []
    for session in sessions.values():
        parent = sessions.get(session["parent"])
        relationship = (
            "Child of " + escape(parent["name"]) if parent else "Root"
        )
        rows.append(f"""
        <section>
          <h3>{escape(session['name'])}</h3>
          <p>{relationship} · {escape(session['mapping'])}</p>
          <p>Coverage · {escape(session['coverage'])}</p>
          <small>Session {escape(session['id'])}
          · Thread {escape(session['thread'])}</small>
        </section>""")
    return f"""
    <ul>{notes}</ul>
    <p>Links are grouped by origin. Their order does not establish
    when events occurred. A session identifies where a record was
    found. A commit alone cannot identify who edited a file.</p>
    <p>Base <code>{escape(report['base'])}</code><br>
       Head <code>{escape(report['head'])}</code></p>
    <div class="sessions">{''.join(rows)}</div>"""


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
    <article id="{anchor}" hidden>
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


def permitted_text(record):
    allowed = ("complete", "excerpt", "redacted")
    if record["disclosure"] not in allowed:
        return ""
    return record["text"] or ""


def preview(record):
    text = permitted_text(record)
    if not text:
        return "<p>No permitted text available.</p>"
    if len(text) > PREVIEW_LENGTH:
        focus = record["focus"]
        start = text.index(focus)
        length = len(focus) if focus else len(text)
        end = start + min(length, PREVIEW_LENGTH)
        prefix = "…" if start else ""
        suffix = "…" if end < len(text) else ""
        text = prefix + text[start:end] + suffix
    return f"<blockquote>{escape(text)}</blockquote>"


def evidence_cards(links, anchor, records, sessions, sources):
    groups = {}
    for number, link in enumerate(links, 1):
        record = records[link["observation"]]
        session = sessions[record["session"]]
        source = sources.setdefault(
            record["id"], f"source-{len(sources) + 1}"
        )
        entry = evidence(
            link, record, session, f"{anchor}-link-{number}", source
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


def record_description(record):
    observed = record["observed"] or record["disclosure"]
    return f"""
    <p><strong>Observed type · {escape(observed)}</strong></p>
    <p>Case author’s description · {escape(record['kind'])}</p>"""


def evidence(link, record, session, anchor, source):
    relationship = {
        "reviewed": "Reviewed association",
        "explicit": "Explicit reference",
        "unknown": "Unknown relationship",
    }[link["relationship"]]
    relationship += " · Review by " + escape(link["reviewer"])
    caveat = escape(link["uncertainty"] or "")
    return f"""
    <div id="{anchor}">
      <h4 id="{anchor}-label">{escape(link['label'])}</h4>
      <p>Recorded in {escape(session['name'])}</p>
      {preview(record)}
      {record_description(record)}
      <div class="source">
        <a href="#{anchor}" data-source="{source}" id="{anchor}-open"
           aria-haspopup="dialog"
           aria-labelledby="{anchor}-open {anchor}-label">
          Open source</a>
        <span>{escape(record['provenance'])} ·
        {escape(record['disclosure'])}</span>
      </div>
      <p class="relation">{relationship}</p>
      <p>{caveat}</p>
    </div>"""


def source_dialog(source, record, session):
    text = permitted_text(record)
    focus = record["focus"]
    content = escape(text) or "No permitted text available."
    if focus and focus in text:
        before, match, after = text.partition(focus)
        content = (
            f"{escape(before)}<mark>{escape(match)}</mark>"
            f"{escape(after)}"
        )
    timestamp = escape(record["timestamp"] or "Time unknown")
    location = "Source line unavailable"
    if record["line"] is not None:
        location = f"line {int(record['line'])}"
    return f"""
    <dialog id="{source}" aria-labelledby="{source}-title">
      <div class="row">
        <h2 id="{source}-title">
          Recorded in {escape(session['name'])}
        </h2>
        <button type="button" autofocus>Close</button>
      </div>
      {record_description(record)}
      <p>{escape(record['provenance'])}
      · {escape(record['disclosure'])} · {timestamp}</p>
      <details>
        <summary>Session {escape(session['id'])} ·
        {location}</summary>
        Thread {escape(session['thread'])}<br>
        Record {escape(record['id'])} ·
        Origin {escape(record['origin'])}
      </details>
      <div class="text" tabindex="0">{content}</div>
    </dialog>"""
