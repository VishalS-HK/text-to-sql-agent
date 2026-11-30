"""Smoke test: proves the package imports and pytest + CI are wired up."""

import app


def test_package_has_version():
    assert app.__version__ == "0.1.0"
