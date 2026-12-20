from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[3]
TESTS = Path("tests")
SELF_TESTS = TESTS / "test-runner"
REPORT_DIRECTORY = TESTS / "results"
REPORT = REPORT_DIRECTORY / "overview.md"
