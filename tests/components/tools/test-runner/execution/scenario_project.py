"""Use only synthetic scenarios in a private checkout."""

import io
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import indent
from unittest.mock import patch

from discovery.manifests import Target
from discovery.paths import REPOSITORY, SCENARIOS
from execution import scheduler
from execution.capacity import Capacity
from execution.progress import Progress
from reporting.live_display import LiveDisplay

IMPORTS = """\
import os
import sys
import time
import unittest
from pathlib import Path
from execution.steps import Scenario
"""

AVAILABLE = Capacity(
    memory_mib=100,
    storage_mib=100,
    results_mib=100,
    staging_mib=100,
)


class Lease:
    def __init__(self):
        self.reserved = []
        self.pending = set()

    def reserve(self, target):
        self.reserved.append(target)
        self.pending.add(target)

    def confirm_cleanup(self, target):
        self.pending.remove(target)


class ScenarioProject(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        runner = "tools/test-runner"
        shutil.copytree(REPOSITORY / runner, self.root / runner)
        repository = patch.object(scheduler, "REPOSITORY", self.root)
        repository.start()
        self.addCleanup(repository.stop)
        self.lease = Lease()
        self.display = io.StringIO()
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()

    def scenario(self, name, body, memory=10, storage=10):
        source = "class Check(Scenario):\n"
        source += "    def test_action(self):\n"
        source += "        self.require_scenarios()\n"
        source += indent(body, "        ")
        path = SCENARIOS / f"test_{name}.py"
        self.write(path, source)
        return Target(path, "Check.test_action", (), memory, storage)

    def write(self, path, source):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(IMPORTS + source, encoding="utf-8")

    def execute(
        self, *targets, ready=None, measure=lambda: AVAILABLE,
        guest_root=None,
    ):
        if ready is None:
            ready = targets
        self.progress = Progress(
            len(ready), LiveDisplay("Scenarios", self.display)
        )
        output = redirect_stdout(self.stdout)
        with output, redirect_stderr(self.stderr):
            return scheduler.run(
                targets, ready=ready, measure=measure,
                progress=self.progress, lease=self.lease,
                stable=lambda: True, scratch=self.root,
                guest_root=guest_root, run_id="synthetic",
            )
