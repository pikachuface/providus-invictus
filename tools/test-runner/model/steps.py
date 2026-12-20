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
        if not isinstance(label, str) or not label.strip():
            raise ValueError("A step label must be non-empty text")
        if self._plan_step is None:
            return nullcontext()
        return self._plan_step(label)
