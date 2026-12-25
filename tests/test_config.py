"""Tests for the preferences file and the regular expressions for the output of emerge."""

import os

import pytest

from porthole._xml.xmlmgr import XMLManager, XMLManagerError
from porthole.config.configuration import PortholeConfiguration

DATA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "porthole") + os.sep


def test_xml_round_trip(tmp_path):
    path = str(tmp_path / "prefs.xml")
    values = {"/window/width": 500, "/window/title": "a <b> & 'c' é", "/window/on": True, "/window/none": None,
              "/history": ["emerge", "", "x & y"]}
    dom = XMLManager(None)
    dom.name, dom.version = "portholeprefs", "1"
    for key, value in values.items():
        dom.additem(key, value)
    dom.save(path)
    dom = XMLManager(path)
    assert {key: dom.getitem(key) for key in values} == values
    with pytest.raises(XMLManagerError):
        dom.getitem("/missing")


@pytest.fixture(scope="module")
def configuration():
    config = PortholeConfiguration()
    config.set_path(DATA_PATH)
    config.load()
    return config


def test_output_filters(configuration):
    assert configuration.isEmerge(">>> Emerging (1 of 2) app-editors/nano-8.7::gentoo")
    assert configuration.isInfo(" * Final size of installed tree: 20 KiB")
    assert configuration.isError("ERROR: app-editors/nano-8.7::gentoo failed (compile phase):")
    assert not configuration.isError("checking for error handling... yes")
    assert configuration.isBadPassword("Sorry, try again.")


def test_output_filters_with_a_long_line(configuration):
    """some of the regular expressions take minutes for a line like these"""
    import time

    start = time.monotonic()
    assert not configuration.isError(" * " + "error: " * 1500 + "failed (" * 1500 + ") " * 1500)
    assert not configuration.isWarning("check" * 2000 + " warning flags" * 2000)
    assert time.monotonic() - start < 5


def test_preferences_are_saved(prefs):
    from porthole.config.preferences import PortholePreferences

    prefs.main.width = 777
    prefs.save()
    assert PortholePreferences([["DATA_PATH", DATA_PATH]]).main.width == 777
