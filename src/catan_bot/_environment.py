"""Look up project settings, including names used by existing installations."""

import os


def setting(name, default=None):
    legacy = name.replace("CATAN_BOT_", "COLONIST_", 1)
    return os.environ.get(name, os.environ.get(legacy, default))


def required_setting(name):
    value = setting(name)
    if value is None:
        raise KeyError(name)
    return value
