"""Tests for the Portage backend, these need a Gentoo system."""

import os

import pytest


@pytest.fixture(scope="module")
def portagelib(prefs):
    from porthole import backends

    if not backends.portage_lib.get_allnodes():
        pytest.skip("there is no package tree")
    return backends.portage_lib


def test_sets_of_the_repositories_are_not_loaded(portagelib, tmp_path, monkeypatch):
    """Porthole does not use them, and they can be anything, e.g. all files of the computer"""
    import portage
    from _emerge.actions import load_emerge_config

    main = portage.settings.repositories.mainRepoLocation()
    if not main or not os.path.isdir(main + "/profiles"):
        pytest.skip("there is no package tree")
    overlay = tmp_path / "overlay"
    for name, content in {
        "profiles/repo_name": "hostile\n",
        "metadata/layout.conf": "masters = gentoo\n",
        "sets.conf": "[big]\nclass = portage.sets.files.StaticFileSet\nmultiset = true\ndirectory = %s/files\n" % overlay,
        "files/a": "a/b\n",
        "files/a.metadata": "description:\nit was read\n",
    }.items():
        (overlay / name).parent.mkdir(parents=True, exist_ok=True)
        (overlay / name).write_text(content)
    monkeypatch.setenv("PORTAGE_REPOSITORIES", "[DEFAULT]\nmain-repo = gentoo\n[gentoo]\nlocation = %s\n"
                       "[hostile]\nlocation = %s\n" % (main, overlay))
    settings, trees = load_emerge_config()[:2]
    trees = trees[settings["EROOT"]]
    assert "a" in trees["root_config"].sets  # that is what emerge does
    monkeypatch.setattr("portage._sets.SetConfig.__init__", lambda *args: pytest.fail("the sets were loaded"))
    new_trees = portagelib.load_trees()
    assert str(overlay) in new_trees["porttree"].dbapi.porttrees
    # everything else is the same
    assert set(new_trees) == set(trees) - {"root_config"}
    assert dict(new_trees["vartree"].settings.items()) == dict(settings.items())
    # portage fails if a file is a link to itself
    (overlay / "profiles" / "arch.list").symlink_to("arch.list")
    with pytest.raises(portagelib.RepositoryError, match="arch.list"):
        portagelib.load_trees()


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
    from porthole.loaders import changelog

    log = "2026-01-02\x1fMe\x1fone\x1etwo\n\x1e\n2026-01-01\x1fMe\x1fthree\n\x1e\n"
    monkeypatch.setattr(changelog.shutil, "which", lambda name: name)
    monkeypatch.setattr(changelog.os.path, "exists", lambda path: True)
    monkeypatch.setattr(changelog, "run_git", lambda repository, *args: "false\n" if "rev-parse" in args else log)
    text = changelog.read_git_log("/overlay", "a/b")
    assert "one" in text and "three" in text


def test_git_output_is_limited(portagelib, monkeypatch, tmp_path):
    """a commit message can have any size"""
    import subprocess

    from porthole.loaders import changelog

    program = tmp_path / "git"
    program.write_text("#!/bin/sh\ncase $3 in rev-parse) echo false;; log) printf '2026-01-02\\037Me\\037'; yes;; *) exit 1; esac")
    program.chmod(0o755)
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    text = changelog.read_git_log(str(tmp_path), "a/b")
    assert "2026-01-02; Me:" in text and len(text) < 3 * changelog.MAX_SIZE
    with pytest.raises(subprocess.CalledProcessError):
        changelog.run_git(str(tmp_path), "x")
    monkeypatch.setattr(changelog, "TIMEOUT", 0.2)
    program.write_text("#!/bin/sh\nexec sleep 60")
    assert changelog.read_git_log(str(tmp_path), "a/b") == ""


def test_files_of_a_package(portagelib, monkeypatch, tmp_path):
    """an overlay can have anything in the place of a file, e.g. an endless one"""
    from types import SimpleNamespace

    from porthole.loaders.loaders import get_textfile

    directory = tmp_path / "a" / "b"
    directory.mkdir(parents=True)
    (directory / "link").symlink_to("/dev/zero")
    (directory / "directory").mkdir()
    (directory / "normal").write_text("text")
    with open(directory / "huge", "wb") as f:
        f.truncate(2 ** 40)
    database = SimpleNamespace(porttrees=[str(tmp_path)], findname2=lambda cpv: (str(directory / "b-1.ebuild"), str(tmp_path)))
    monkeypatch.setattr(portagelib.settings, "portdb", database)
    assert portagelib.get_package_file("a/b", "normal") == str(directory / "normal")
    for name in ("link", "directory", "huge", "missing"):
        assert portagelib.get_package_file("a/b", name) == ""
    for name in ("link", "huge"):
        (directory / "Manifest").symlink_to(name)
        assert "Unknown" in portagelib.get_size("a/b-1")
        (directory / "Manifest").unlink()
    monkeypatch.setattr("porthole.loaders.loaders.MAX_SIZE", 1000)
    assert len(get_textfile("/dev/zero")) == 1000


def test_lines_with_many_tabs(portagelib):
    """GTK needs minutes to show such a line"""
    from porthole.loaders.loaders import MAX_TABS, limit_tabs

    normal = "\tsrc_install() {\n\t\tdefault\n\t}\n" * MAX_TABS
    assert limit_tabs(normal) == normal
    assert limit_tabs(normal + "a\t" * (MAX_TABS + 1) + "\n\tb") == normal + "a " * (MAX_TABS + 1) + "\n\tb"


@pytest.mark.parametrize("error", [IsADirectoryError, "PermissionDenied"])
def test_an_ebuild_that_can_not_be_read(portagelib, monkeypatch, error):
    """one such package stopped the search for upgrades"""
    import portage.exception

    error = getattr(portage.exception, error) if isinstance(error, str) else error

    def xmatch(*args, **kwargs):
        raise error("/overlay/a/b/b-1.ebuild")

    monkeypatch.setattr(portagelib.settings.portdb, "xmatch", xmatch)
    assert portagelib.get_versions("a/b") == [] and portagelib.get_best_ebuild("a/b") == ""


def test_masking_reason_without_an_ebuild(portagelib):
    assert portagelib.get_masking_reason("app-misc/does-not-exist-1") == portagelib._("No masking reason given")


def test_flags_without_an_ebuild(portagelib, monkeypatch):
    from porthole import db
    from porthole.backends.utilities import get_reduced_flags

    monkeypatch.setattr(db.userconfigs, "get_user_config", lambda *args, **kwargs: {"a/b-1": ["x"]})
    monkeypatch.setattr(portagelib.settings, "SystemUseFlags", ["a"])
    assert get_reduced_flags("") == ["a"]


@pytest.mark.parametrize("answer", [
    b"garbage\r\n\r\n", b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nffff\r\nabc",
    b"HTTP/1.1 302 x\r\nLocation: http://a b/\r\n\r\n", b'HTTP/1.1 200 OK\r\n\r\n<?xml version="1.0" encoding="zlib"?><feed/>',
    b'HTTP/1.1 200 OK\r\n\r\n<!DOCTYPE feed [<!ENTITY a "a">]><feed/>',
    b'HTTP/1.1 200 OK\r\n\r\n<!DOCTYPE feed SYSTEM "x"><feed>&a;</feed>'])
def test_changelog_with_a_wrong_answer(portagelib, monkeypatch, answer):
    """it said "Loading the changelog..." forever"""
    import socket
    import threading

    from porthole.loaders import changelog

    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        connection = server.accept()[0]
        connection.recv(65536)
        connection.sendall(answer)
        connection.close()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setattr(changelog, "FEED_URL", "http://127.0.0.1:%d/%%s" % server.getsockname()[1])
    shown = []
    changelog.ChangelogLoader(None).run("a/b", "/nothing", True, lambda *args: shown.append(args))
    server.close()
    assert "could not be downloaded" in shown[0][1] and shown[0][2] is False


def test_metadata(portagelib, tmp_path):
    import time

    path = tmp_path / "metadata.xml"
    path.write_text("<pkgmetadata><maintainer><email>a@example.org</email></maintainer><longdescription>%s"
                    "</longdescription></pkgmetadata>" % ("a\n" * 200000))
    start = time.monotonic()
    metadata = portagelib.parse_metadata(str(path))
    assert time.monotonic() - start < 10
    assert len(metadata.longdescription) == 399999 and metadata.maintainers == [{"email": "a@example.org"}]
    path.write_text("<pkgmetadata>")
    assert portagelib.parse_metadata(str(path)) is None
    assert portagelib.parse_metadata(str(tmp_path)) is None  # not an URL
    path.write_bytes(b"<pkgmetadata>%s</pkgmetadata>" % (b"<a/>" * 300000))  # larger than any real file
    assert portagelib.parse_metadata(str(path)) is None


@pytest.mark.parametrize("start", [
    '<?xml version="1.0" encoding="zlib"?>', '<?xml version="1.0" encoding="undefined"?>',
    '<?xml version="1.0" encoding="utf-7"?>', '<?xml version="1.0" encoding="x"?>',
    '<!DOCTYPE pkgmetadata [<!ENTITY a "%s">]>' % ("<a/>" * 100000),
    '<!DOCTYPE pkgmetadata [<!ENTITY % a "">]>'])
def test_metadata_that_is_refused(portagelib, tmp_path, start):
    """an encoding that python does not know, and entities that make it take minutes"""
    path = tmp_path / "metadata.xml"
    path.write_text(start + "<pkgmetadata>%s</pkgmetadata>" % ("&a;" * 200 if "ENTITY a" in start else ""))
    assert portagelib.parse_metadata(str(path)) is None


def test_metadata_with_a_doctype(portagelib, tmp_path):
    path = tmp_path / "metadata.xml"
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE pkgmetadata SYSTEM "https://www.gentoo.org/dtd/metadata.dtd">\n'
                    '<pkgmetadata><longdescription>a &amp; \u00e4 &#98;</longdescription></pkgmetadata>', encoding="utf-8")
    assert portagelib.parse_metadata(str(path)).longdescription == "a & \u00e4 b"


def test_long_variables(portagelib):
    from porthole.backends.utilities import abs_list

    assert portagelib.limit_value("a  b") == "a  b"
    assert portagelib.limit_value("a " * 100000) == ("a " * portagelib.MAX_WORDS).strip()
    assert len(portagelib.limit_value("a" * 10 ** 6)) == portagelib.MAX_LENGTH
    assert abs_list(["+a", "-b", "c", "+", "-"]) == ["a", "b", "c"]


@pytest.mark.parametrize("reason", ["# line\n" * 5000, "# " + "a" * 100000 + "\n", "# " + "a b " * 50000 + "\n"])
def test_long_masking_reason(portagelib, monkeypatch, display, reason):
    """the user has to see the question below it, and the buttons"""
    from porthole.dialogs.comment import CommentDialog

    monkeypatch.setattr(portagelib.portage, "getmaskingreason", lambda *args, **kwargs: (reason, "/x/package.mask"))
    text = portagelib.get_masking_reason("a/b-1")
    assert text.endswith("...\nin file: /x/package.mask")
    dialog = CommentDialog(None, text, "gtk-ok")
    width, height = dialog.get_preferred_size()[1].width, dialog.get_preferred_size()[1].height
    dialog.destroy()
    assert width < 1000 and height < 1000
    monkeypatch.setattr(portagelib.portage, "getmaskingreason", lambda *args, **kwargs: ("# why\n", None))
    assert portagelib.get_masking_reason("a/b-1") == "# why"


def test_estimate(portagelib, tmp_path):
    from porthole.utils.utils import estimate

    log = tmp_path / "emerge.log"
    log.write_text("".join("%s:  %s emerge (1 of 1) sys-libs/zlib-1.3 to /\n" % (time, action) for time, action in (
        (100, ">>>"), (160, "::: completed"), ("9" * 5000, ">>>"), ("9" * 5000, "::: completed"))))
    assert estimate("zlib", str(log)).total_seconds() == 60
    assert estimate("glibc", str(log)) is None
    # a build can write to the log file, only the last part of it is read
    text = log.read_text()
    with open(log, "w") as f:
        f.truncate(200 * 2 ** 30)
        f.seek(0, os.SEEK_END)
        f.write("\n" + text)
    assert estimate("zlib", str(log)).total_seconds() == 60
