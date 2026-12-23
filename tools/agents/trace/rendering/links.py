"""Cross-reference selected records without inferring new links."""

from collections import Counter, defaultdict
from html import escape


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
