"""Tests for the Portage backend, these need a Gentoo system."""

import pytest


@pytest.fixture(scope="module")
def portagelib(prefs):
    from porthole import backends

    if not backends.portage_lib.get_allnodes():
        pytest.skip("there is no package tree")
    return backends.portage_lib


def test_version_sort(portagelib):
    from porthole.backends.version_sort import ver_sort

    names = ["a/b-1.10", "a/b-1.9", "a/b-1.9-r1", "a/b-1.10_rc1", "a/b-9999"]
    assert ver_sort(names) == ["a/b-1.9", "a/b-1.9-r1", "a/b-1.10_rc1", "a/b-1.10", "a/b-9999"]


@pytest.mark.parametrize("atom, expected", [
    ("app-editors/nano", ("app-editors/nano", "", "")),
    ("=app-editors/nano-8.7-r1", ("app-editors/nano", "=", "8.7-r1")),
    (">=dev-lang/python-3.13:3.13[ssl]", ("dev-lang/python", ">=", "3.13")),
    ("not an atom", ("", "", "")),
])
def test_split_atom(portagelib, atom, expected):
    assert tuple(portagelib.split_atom_pkg(atom)) == expected


def test_package_information(portagelib):
    from porthole.db.package import Package

    package = Package("sys-apps/portage")
    assert package.get_installed()
    assert package.get_best_ebuild().startswith("sys-apps/portage-")
    assert package.get_versions()
    assert package.get_properties().description
    assert package.get_properties().get_slot() == "0"
    assert package.get_properties().get_homepages()
    assert portagelib.get_installed_files(package.get_latest_installed())
    assert portagelib.get_size(package.get_best_ebuild())
    package.update_info()
    assert package.is_upgradable() in (-1, 0, 1)


def test_unknown_package(portagelib):
    from porthole.db.package import Package

    package = Package("app-misc/does-not-exist")
    assert package.get_installed() == []
    assert package.get_default_ebuild() == ""
    assert package.get_properties().description == ""


def test_hard_masked(portagelib):
    config = portagelib.settings.settings
    names = [name for name in portagelib.get_allnodes() if name in config.pmaskdict]
    assert names
    masked = {name: portagelib.get_hard_masked(name) for name in names}
    assert any(all_masked for all_masked, still_masked in masked.values())
    for all_masked, still_masked in masked.values():
        assert set(still_masked) <= set(all_masked)


def test_dependency_atoms(portagelib):
    from porthole.packagebook.depends import atomize_depends_list

    depends = ["a/b", "||", "(", "c/d", ">=e/f-1:2=", ")", "ssl?", "(", "!g/h[x(-)?]", ")", "!nls?", "(", "~i/j-1", ")"]
    assert repr(atomize_depends_list(depends)) == "[a/b, ||[c/d, >=e/f-1:2=], ssl?[!g/h[x(-)?]], !nls?[~i/j-1]]"


def test_search(portagelib):
    import types

    from porthole.readers.search import SearchReader

    packages = [(name, types.SimpleNamespace(full_name="app/" + name)) for name in ("nano", "c++-tool", "vim")]
    descriptions = {"app/nano": "A text editor", "app/vim": None}

    def search(term, use_descriptions=True):
        reader = SearchReader(packages, use_descriptions, term, descriptions)
        reader.run()
        return list(reader.package_list)

    assert search("EDITOR") == ["app/nano"]
    assert search("editor", False) == []
    assert search("c++") == ["app/c++-tool"]
    assert search("(") == []


def test_root_prefix(prefs, monkeypatch):
    from porthole.utils import utils

    monkeypatch.setattr(utils, "sudo_x_ok", True)
    command = utils.root_prefix() + "emerge -av app-editors/nano"
    assert utils.split_root_prefix(command) == ('sudo -p "Password: " ', "emerge -av app-editors/nano")
    assert not utils.pretend_check(command)
    assert utils.pretend_check("emerge -pv app-editors/nano")
    assert utils.pretend_check('USE="a -cups" emerge --pretend app-editors/nano')
    assert not utils.pretend_check('USE="a -cups" emerge app-portage/porthole')
    monkeypatch.setattr(prefs.globals, "su", "sudo")
    assert utils.su_command(["x", "a b", "$(id)"]).endswith("x 'a b' '$(id)'")
