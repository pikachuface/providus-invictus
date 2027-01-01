from pathlib import Path
from traceback import walk_tb


def location(error):
    if error.__traceback__ is None:
        return f"{type(error).__name__} in the secret manager."
    frame, line = list(walk_tb(error.__traceback__))[-1]
    return f"{type(error).__name__} in {Path(frame.f_code.co_filename).name} at line {line}"
