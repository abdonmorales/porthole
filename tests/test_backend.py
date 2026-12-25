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


def test_dependents(portagelib):
    dependents = portagelib.get_dependents("sys-libs/glibc")
    assert dependents == sorted(dependents)
    for ebuild, dependency, keys in dependents:
        assert portagelib.get_full_name(ebuild) != "sys-libs/glibc"
        assert portagelib.get_full_name(dependency) == "sys-libs/glibc"
        assert set(keys) <= set(portagelib.DEPEND_KEYS)
    assert portagelib.get_dependents("app-misc/does-not-exist") == []


def test_git_changelog(portagelib, tmp_path):
    import shutil
    import subprocess

    from porthole.loaders.changelog import read_git_log

    if not shutil.which("git"):
        pytest.skip("git is not installed")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=Me", "-c", "user.email=me@example.org", *args], cwd=tmp_path, check=True)

    assert read_git_log(str(tmp_path), "a/b") == ""
    git("init", "-q")
    for name in ("a/b", "a/c"):
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "x.ebuild").touch()
        git("add", ".")
        git("commit", "-q", "-m", name + ": new package", "-m", "More about it")
    log = read_git_log(str(tmp_path), "a/b")
    assert "Me:\n  a/b: new package\n\n  More about it" in log
    assert "a/c" not in log


@pytest.mark.parametrize("option", ["uploadpack", "ssh", "ext", "alias"])
def test_git_changelog_runs_no_other_program(portagelib, tmp_path, option):
    """the .git directory of an overlay has a configuration file, that must not
       be able to run a program when the user looks at the changes"""
    import shutil
    import subprocess

    from porthole.loaders.changelog import read_git_log

    if not shutil.which("git"):
        pytest.skip("git is not installed")

    def git(directory, *args):
        subprocess.run(["git", "-c", "user.name=Me", "-c", "user.email=me@example.org", *args], cwd=directory, check=True)

    source, overlay, started = tmp_path / "source", tmp_path / "overlay", tmp_path / "started"
    program = tmp_path / "program"
    program.write_text("#!/bin/sh\ntouch '%s'\nexit 1\n" % started)
    program.chmod(0o755)
    (source / "a" / "b").mkdir(parents=True)
    (source / "a" / "b" / "x.ebuild").touch()
    git(source, "init", "-q")
    git(source, "config", "uploadpack.allowFilter", "true")
    git(source, "add", ".")
    git(source, "commit", "-q", "-m", "new package")
    # this one does not have the directories, git gets them when it needs them
    git(tmp_path, "clone", "-q", "--no-checkout", "--filter=tree:0", source.as_uri(), str(overlay))
    if option == "uploadpack":
        git(overlay, "config", "remote.origin.uploadpack", str(program))
    elif option == "ssh":
        git(overlay, "config", "remote.origin.url", "ssh://example.org/x")
        git(overlay, "config", "core.sshCommand", str(program))
    elif option == "ext":
        git(overlay, "config", "remote.origin.url", "ext::%s" % program)
        git(overlay, "config", "protocol.ext.allow", "always")
    else:
        git(overlay, "config", "remote.origin.vcs", "x")
        git(overlay, "config", "protocol.x.allow", "always")
        git(overlay, "config", "alias.remote-x", "!" + str(program))
    read_git_log(str(overlay), "a/b")
    assert not started.exists()


def test_git_changelog_with_control_characters(portagelib, monkeypatch):
    import subprocess

    from porthole.loaders import changelog

    log = "2026-01-02\x1fMe\x1fone\x1etwo\n\x1e\n2026-01-01\x1fMe\x1fthree\n\x1e\n"
    monkeypatch.setattr(changelog.shutil, "which", lambda name: name)
    monkeypatch.setattr(changelog.os.path, "exists", lambda path: True)
    monkeypatch.setattr(changelog.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(
        args, 0, stdout="false\n" if "rev-parse" in args else log))
    text = changelog.read_git_log("/overlay", "a/b")
    assert "one" in text and "three" in text
