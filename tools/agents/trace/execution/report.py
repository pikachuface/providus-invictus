"""Validate the complete result before creating a private output."""

from ..adapters.files import read_input, write_evidence, write_private
from ..models.validation import validate


# Read the input first so a missing dependency cannot mask an
# input error. Each operation loads only the modules it needs.
def select_evidence(source, target):
    case = read_input(source)

    from .selection import select

    report = select(case, source.parent)
    validate(report)
    write_evidence(target, report)


def render_html(source, target):
    report = read_input(source)

    from ..views.documents.page import render_report

    validate(report)
    html = render_report(report)
    write_private(target, html)
