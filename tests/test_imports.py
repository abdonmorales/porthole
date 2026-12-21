"""Every module must import."""

import importlib
import pkgutil

import pytest

import porthole

MODULES = sorted(module.name for module in pkgutil.walk_packages(porthole.__path__, "porthole.", onerror=lambda name: None)
                 if ".plugins." not in module.name)


def test_modules_were_found():
    assert "porthole.mainwindow" in MODULES


@pytest.mark.parametrize("name", MODULES)
def test_import(name, prefs):
    importlib.import_module(name)
