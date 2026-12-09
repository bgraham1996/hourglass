"""Shared test setup."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolated_config(tmp_path_factory, monkeypatch):
    """Never read the user's real ~/.config/hourglass/config.toml: point at a missing file.

    Tests that want settings write their own file and set HOURGLASS_CONFIG to it.
    """
    missing = tmp_path_factory.mktemp("config") / "config.toml"
    monkeypatch.setenv("HOURGLASS_CONFIG", str(missing))
    return missing
