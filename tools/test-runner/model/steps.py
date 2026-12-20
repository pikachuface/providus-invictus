import unittest
from contextlib import nullcontext


class Scenario(unittest.TestCase):
    """Run named steps with or without a progress display."""

    def run(self, result=None):
        self._plan_step = getattr(result, "plan_step", None)
        try:
            return super().run(result)
        finally:
            self._plan_step = None

    def step(self, label: str):
        if self._plan_step is None:
            return nullcontext()
        return self._plan_step(label)
