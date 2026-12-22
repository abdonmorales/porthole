"""Tests for the version number and the packaging metadata."""

import configparser
import os
import re

import pytest

from porthole.version import copyright, version

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def test_version_format():
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert "copyright" in copyright.lower()


def test_documents_describe_this_version():
    assert read("NEWS").startswith("\n%s:\n" % version)
    assert read("README.md").startswith("# Porthole %s\n" % version)


def test_desktop_file():
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read_string(read("porthole.desktop"))
    entry = parser["Desktop Entry"]
    assert entry["Exec"] == "porthole"
    assert os.path.exists(os.path.join(ROOT, "porthole", "pixmaps", entry["Icon"] + ".png"))


def test_start_options(capsys):
    from porthole.startup import main

    assert main(["--version"]) == 0
    assert version in capsys.readouterr().out
    assert main(["--no-such-option"]) == 1
    assert main(["--backend", "other"]) == 1


@pytest.mark.parametrize("name", [f for f in os.listdir(os.path.join(ROOT, "porthole", "glade")) if f.endswith(".glade")])
def test_glade_signals_have_handlers(name):
    """GTK aborts the connection of all signals if one has no handler."""
    import xml.etree.ElementTree as ElementTree

    code = ""
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, "porthole")):
        for f in files:
            if f.endswith(".py"):
                with open(os.path.join(dirpath, f), encoding="utf-8") as source:
                    code += source.read()
    tree = ElementTree.parse(os.path.join(ROOT, "porthole", "glade", name))
    for signal in tree.iter("signal"):
        assert re.search("[\"']%s[\"']" % signal.get("handler"), code), signal.get("handler")
