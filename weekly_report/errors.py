"""One error type for problems the person running the tool can fix."""


class InputError(Exception):
    """A missing file, a file in the wrong shape or a mistake in the config.

    The command line prints the message on one line and exits with code 2,
    so nobody has to read a Python traceback to find a typo in a path.
    """
