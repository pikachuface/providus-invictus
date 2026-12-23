from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
from string import Template

from . import activity, agents, instructions
from .changes import SHORT_REVISION, render_changes
from .links import Explorer
from .sources import source_dialog


ASSETS = Path(__file__).parent


def render_report(report: dict) -> str:
    """Render a validated, reviewed case for offline use."""
    explorer = Explorer(report)
    navigation, changes = render_changes(report["changes"], explorer)

    dialogs = []
    # Keep one copy of each linked source across all related diffs.
    for record in explorer.events:
        session = explorer.sessions[record["session"]]
        source = explorer.source(record)
        dialogs.append(source_dialog(source, record, session))

    indexes, pages = render_sections(explorer)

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
        coverage=coverage(report),
        indexes=indexes,
        pages=pages,
        navigation=navigation,
        changes=changes,
        dialogs="".join(dialogs),
    )


def asset_hash(text):
    digest = sha256(text.encode("utf-8")).digest()
    return b64encode(digest).decode("ascii")


def coverage(report):
    notes = "".join(
        f"<li>{escape(note)}</li>" for note in report["limitations"]
    )
    return f"""
    <ul>{notes}</ul>
    <p>Links are grouped by origin. Their order does not establish
    when events occurred. A session identifies where a record was
    found. A commit alone cannot identify who edited a file.</p>
    <p>Base <code>{escape(report['base'])}</code><br>
       Head <code>{escape(report['head'])}</code></p>"""


def render_sections(explorer):
    indexes = []
    pages = []
    views = [
        ("agents", agents.NOTE, agents.items(explorer)),
        ("activity", activity.NOTE, activity.items(explorer)),
        (
            "instructions",
            instructions.NOTE,
            instructions.items(explorer),
        ),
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
