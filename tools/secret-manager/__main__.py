import sys
from pathlib import Path

from command import main

sys.exit(main(Path(__file__).resolve().parents[2], sys.argv[1:]))
