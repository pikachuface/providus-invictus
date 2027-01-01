from pathlib import Path
from traceback import walk_tb


def location(error):
    where = "the secret manager"
    if error.__traceback__ is not None:
        frame, line = list(walk_tb(error.__traceback__))[-1]
        where = f"{Path(frame.f_code.co_filename).name} at line {line}"
    return f"{type(error).__name__} in {where}. Details are hidden to keep values private."
