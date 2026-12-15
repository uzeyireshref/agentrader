"""Capture one successful command against the test database."""
from contextlib import redirect_stdout
from io import StringIO
import json


def json_command(main, database):
    def call(args):
        with redirect_stdout(StringIO()) as output:
            code = main(['--database', str(database), *args])
        text = output.getvalue()
        if code != 0:
            raise AssertionError(text)
        return json.loads(text)

    return call
