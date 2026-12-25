from unittest import TestCase

from tools.lab.models import first_plan


def resource(*actions, importing=False):
    change = {"actions": list(actions)}
    if importing:
        change["importing"] = {"id": "name=bridge"}
    return {"change": change}


class FirstPlanTests(TestCase):
    def test_require_both_kinds_and_allow_growth(self):
        imports = [resource("no-op", importing=True)]
        creates = [resource("create")]

        for changes in ([], imports, creates):
            self.assertFalse(first_plan.accepts(changes))

        for changes in (imports + creates, creates * 3 + imports * 2):
            self.assertTrue(first_plan.accepts(changes))

    def test_reject_one_unexpected_change_among_valid_changes(self):
        valid = [
            resource("no-op", importing=True),
            resource("create"),
        ]

        for unexpected in (
            resource("no-op"),
            resource("create", importing=True),
            {"change": {"actions": ["create"], "importing": {}}},
            resource("update", importing=True),
            resource("update"),
            resource("delete"),
            resource("delete", "create"),
            resource("create", "delete"),
            resource("read"),
            resource("forget"),
        ):
            with self.subTest(unexpected=unexpected):
                changes = valid + [unexpected]
                self.assertFalse(first_plan.accepts(changes))
