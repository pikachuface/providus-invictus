import unittest
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Optional


class Scenario(unittest.TestCase):
    """Run named steps with or without a progress display."""

    def run(self, result=None):
        self._reporter = result
        try:
            return super().run(result)
        finally:
            self._reporter = None

    def require_scenarios(self) -> None:
        """Call before any work that needs explicit opt-in."""
        reporter = getattr(self, "_reporter", None)
        if getattr(reporter, "scenarios_enabled", False) is not True:
            self.skipTest("Run with --scenarios to enable this test")

    def before_boot(self) -> Optional[Path]:
        """Return the private disk directory for disk launches."""
        self.require_scenarios()
        return self._reporter.before_boot()

    @property
    def guest_directory_identity(self) -> Optional[tuple[int, int]]:
        """Device and inode pinned for the current disk grant."""
        reporter = getattr(self, "_reporter", None)
        return getattr(reporter, "guest_directory_identity", None)

    def disposed(self) -> None:
        self._reporter.disposed()

    def step(self, label: str):
        if not isinstance(label, str) or not label.strip():
            raise ValueError("A step label must be non-empty text")
        if not hasattr(self._reporter, "plan_step"):
            return nullcontext()
        return self._reporter.plan_step(label)

    @contextmanager
    def subTest(self, *args, **kwargs):
        with super().subTest(*args, **kwargs):
            try:
                yield
            except Exception as error:
                # Older unittest versions report failures after
                # teardown.
                if hasattr(self._reporter, "remember_subtest"):
                    self._reporter.remember_subtest(error)
                raise
