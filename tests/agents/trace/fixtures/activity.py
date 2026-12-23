import json

from tests.agents.trace.fixtures.trial import EXCLUDED, Trial


class ActivityTrial(Trial):
    def setUp(self):
        super().setUp()
        session = self.data["sessions"][1]
        session["requested"] = {
            "model": None,
            "effort": "high",
            "basis": "Selected assignment",
        }
        session["configured"] = {
            "model": "example",
            "effort": "medium",
            "basis": "Reviewed snapshot",
        }

        request, sent, review = self.entries
        self.review = review
        sent["instruction"] = "sent"
        review["order"] = {
            "after": request["id"],
            "basis": "The recheck explicitly quotes the request.",
        }
        review["check"] = {
            "type": "review",
            "revision": self.head,
            "command": None,
            "tests": None,
            "count": None,
            "result": "Accepted the counting rule.",
            "gaps": "Static review only.",
        }
        self.baseline = self.add_record(
            "baseline", 1, tokens(100, 10), usage={
                "previous": None,
                "basis": "No earlier coverage.",
            }
        )
        self.context = self.add_record("context", 3, {
            "type": "turn_context",
            "payload": {
                "model": "example",
                "effort": "high",
                "cwd": EXCLUDED,
            },
        }, turn=True)

        self.brief = self.add_record("brief", 4, {
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [{
                    "type": "input_text",
                    "text": "Rule: return 1. Check the count.",
                }],
            },
        }, instruction="historical brief")
        self.brief.update(text="Rule: return 1.", focus="return 1")
        self.brief["convention"] = {
            "revision": self.base,
            "path": "shipping.py",
            "passage": "return 1",
        }
        task = dict(
            self.brief,
            id="task",
            instruction="received",
            text="Check the count.",
            focus="",
        )
        del task["convention"]
        self.entries.append(task)
        self.sample = self.add_record(
            "sample", 5, tokens(120, 20), usage={
                "previous": "baseline",
                "basis": "Verified original thread and interval.",
            }
        )
        output = self.add_record("run", 6, {
            "type": "response_item",
            "payload": {
                "type": "function_call_output",
                "output": EXCLUDED + "Selected 0 tests.",
            },
        }, check={
            "type": "output",
            "revision": "Working tree after the edit",
            "command": "run tests",
            "tests": "parcel count",
            "count": 0,
            "result": "Exited successfully.",
            "gaps": "No test coverage.",
        })
        output["text"] = "Selected 0 tests."
        self.output_record = output

    def add_record(self, key, line, record, **annotations):
        entry = dict(
            id=key,
            origin=key,
            session="review",
            line=line,
            kind=key,
            provenance="original",
            disclosure="excerpt",
            text="",
            focus="",
            **annotations,
        )
        self.entries.append(entry)
        self.replace_record(entry, json.dumps(record).encode())
        return entry


def tokens(total, last):
    return {
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": total},
                "last_token_usage": {"total_tokens": last},
                "extra": EXCLUDED,
            },
        },
    }
