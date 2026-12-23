"""Present the same permitted text in every view."""

from html import escape


PREVIEW_LENGTH = 200


def locator(record):
    if record["line"] is None:
        return "Source line unavailable"
    if record["provenance"] == "reconstructed":
        return f"Replay position {int(record['line'])}"
    return f"Source line {int(record['line'])}"


def position(record):
    timestamp = escape(record["timestamp"] or "Time unknown")
    return f"{locator(record)} · {timestamp}"


def permitted_text(record):
    allowed = ("complete", "excerpt", "redacted")
    if not record["observed"] or record["disclosure"] not in allowed:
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


def record_description(record):
    observed = record["observed"] or record["disclosure"]
    return f"""
    <p><strong>Observed type · {escape(observed)}</strong></p>
    <p>Case author’s description · {escape(record['kind'])}</p>"""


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
      · {escape(record['disclosure'])} · {position(record)}</p>
      <details>
        <summary>Session {escape(session['id'])}</summary>
        Thread {escape(session['thread'])}<br>
        Record {escape(record['id'])} ·
        Origin {escape(record['origin'])}
      </details>
      <div class="text" tabindex="0">{content}</div>
    </dialog>"""
