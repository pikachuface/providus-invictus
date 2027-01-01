import os
import sys

from execution.run import replace_process_with
from models.entries import SecretError
from views.feedback.errors import location


def main(root, arguments):
    try:
        if arguments:
            if len(arguments) < 4 or arguments[0] != "run" or arguments[2] != "--":
                raise SecretError("Usage: bin/secrets [run FILE -- COMMAND ...]")
            replace_process_with(root, arguments[1], arguments[3:])

        if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
            raise SecretError("Open secrets in a terminal with no redirection.")
        app = application(root)
        app.run()
        return app.return_code
    except SecretError as error:
        print(error, file=sys.stderr)
    except Exception as error:
        print(location(error), file=sys.stderr)
    return 1


def application(root):
    for name in list(os.environ):
        if name.startswith("TEXTUAL_"):
            del os.environ[name]
    # Textual reads TEXTUAL_* on import and can log every keystroke. Keep this import here.
    from views.screens.browser import Secrets

    return Secrets(root)
