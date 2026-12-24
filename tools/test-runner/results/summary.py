from dataclasses import dataclass


@dataclass
class RunSummary:
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    expected_failures: int = 0
    outside_errors: int = 0
    outside_skips: int = 0
    # Declined cases never started and do not count towards total.
    skipped_by_user: int = 0

    @property
    def total(self) -> int:
        return (
            self.passed
            + self.failed
            + self.errors
            + self.skipped
            + self.expected_failures
        )

    def complete(self, status: str):
        if status == "PASS":
            self.passed += 1
        elif status in ("FAIL", "UNEXPECTED SUCCESS"):
            self.failed += 1
        elif status == "ERROR":
            self.errors += 1
        elif status == "SKIP":
            self.skipped += 1
        elif status == "EXPECTED FAILURE":
            self.expected_failures += 1
        else:
            raise ValueError(f"Unknown test outcome: {status!r}")

    def issue(self, status: str):
        if status == "ERROR":
            self.outside_errors += 1
        elif status == "SKIP":
            self.outside_skips += 1
        else:
            raise ValueError(f"Unknown suite outcome: {status!r}")
