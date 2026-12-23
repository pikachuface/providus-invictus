import json
from html.parser import HTMLParser
from pathlib import Path


FIXTURES = Path(__file__).parents[2] / "fixtures"


def load_report(name="report.json"):
    return json.loads((FIXTURES / name).read_text("utf-8"))


def activity_report():
    report = load_report("activity.json")
    records = {r["id"]: r for r in report["observations"]}
    return report, records


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.ids = []
        self.links = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))
        for name, value in attrs:
            if name == "id":
                self.ids.append(value)
            if name == "href":
                self.links.append(value)


def view(html, name):
    marker = f'<article id="{name}"'
    return html.partition(marker)[2].partition("</article>")[0]
