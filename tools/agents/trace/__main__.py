"""Generate one private report from a reviewed local selection."""

import sys
from pathlib import Path

module_mode = bool(__package__)
if module_mode:
    from .command import main
    from .execution import report
else:
    # Find tools.agents.trace without importing from the caller.
    checkout_root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(checkout_root))

    from tools.agents.trace.command import main
    from tools.agents.trace.execution import report


if __name__ == "__main__":
    operations = {
        "select": report.select_evidence,
        "render": report.render_html,
    }
    status = main(sys.argv[1:], operations, module_mode=module_mode)
    sys.exit(status)
