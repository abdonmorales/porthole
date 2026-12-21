"""Shared fixtures.  Tests that need GTK or Portage are skipped where these are
not installed, the Gentoo workflow runs all of them."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="session")
def prefs(tmp_path_factory):
    """the preferences, as startup.py sets them up"""
    gi = pytest.importorskip("gi")
    pytest.importorskip("portage")
    try:
        gi.require_version("Gtk", "3.0")
    except ValueError:
        pytest.skip("GTK 3 is not installed")
    from porthole import config, startup
    from porthole.config import preferences

    home = tmp_path_factory.mktemp("home")
    # do not touch the preferences of the user who runs the tests
    preferences.get_user_home_dir = lambda: str(home)
    config.Prefs = preferences.PortholePreferences([
        ["DATA_PATH", startup.DATA_PATH],
        ["APP", startup.APP],
        ["i18n_DIR", startup.i18n_DIR],
        ["RUN_LOCAL", True],
        ["LOG_FILE_DIR", str(home)],
        ["DB_FILE_DIR", str(home)],
        ["PORTAGE", "portagelib"],
    ])
    config.Config.set_path(startup.DATA_PATH)
    config.Config.load()
    return config.Prefs


@pytest.fixture
def portage_config(tmp_path, monkeypatch):
    """an empty /etc/portage directory for set_config"""
    monkeypatch.setenv("PORTAGE_CONFIGROOT", str(tmp_path))
    path = tmp_path / "etc" / "portage"
    path.mkdir(parents=True)
    return path


@pytest.fixture
def display():
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        pytest.skip("no display")
