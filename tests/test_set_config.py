"""Tests for changing the files in /etc/portage, which is done as root."""

import importlib.util
import os
import subprocess
import sys

import pytest

# it has to work on its own, without the porthole package
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "porthole", "backends", "set_config.py")
spec = importlib.util.spec_from_file_location("set_config", PATH)
set_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(set_config)


def body(path):
    """the lines without the header and comments"""
    return [line for line in path.read_text().splitlines() if line and not line.startswith("#")]


def test_add_and_remove_flags(portage_config):
    path = portage_config / "package.use"
    assert set_config.set_user_config(str(path), name="app-editors/nano", add=["debug", "-nls"])
    assert set_config.set_user_config(str(path), name="app-editors/vim", add=["X"])
    assert body(path) == ["app-editors/nano debug -nls", "app-editors/vim X"]
    assert set_config.set_user_config(str(path), name="app-editors/nano", add=["nls"], remove=["-nls", "debug"])
    assert body(path) == ["app-editors/nano nls", "app-editors/vim X"]
    assert set_config.set_user_config(str(path), name="app-editors/nano", remove=["nls"])
    assert body(path) == ["app-editors/vim X"]


def test_comments_and_other_lines_are_kept(portage_config):
    path = portage_config / "package.use"
    path.write_text("# mine\napp-editors/nano nls  # because\n*/* -kde\n")
    set_config.set_user_config(str(path), name="app-editors/nano", add=["debug"])
    assert path.read_text() == "# mine\napp-editors/nano nls debug  # because\n*/* -kde\n"


def test_masks(portage_config):
    path = portage_config / "package.mask"
    atom = "=app-editors/nano-8.7-r1"
    set_config.set_user_config(str(path), add=[atom])
    set_config.set_user_config(str(path), add=[atom])
    assert body(path) == [atom]
    set_config.set_user_config(str(path), remove=[atom])
    assert body(path) == []


def test_only_portage_files_can_be_changed(portage_config, tmp_path):
    secret = tmp_path / "etc" / "passwd"
    for path in (secret, portage_config / ".." / "passwd", portage_config / "package.use" / ".." / ".." / "passwd",
                 portage_config / "bashrc", "package.use"):
        assert not set_config.set_user_config(str(path), name="a/b", add=["c"])
    assert not secret.exists()
    assert os.listdir(portage_config) == []


@pytest.mark.parametrize("value", ["a\nb/c d", "a b", "$(id)", "`id`", "a#b", '"'])
def test_illegal_values(portage_config, value):
    path = portage_config / "package.use"
    assert not set_config.set_user_config(str(path), name="a/b", add=[value])
    assert not path.exists()


def test_file_mode_is_kept(portage_config):
    path = portage_config / "package.use"
    path.write_text("")
    path.chmod(0o640)
    set_config.set_user_config(str(path), name="a/b", add=["c"])
    assert path.stat().st_mode & 0o777 == 0o640
    assert os.listdir(portage_config) == ["package.use"]


def test_make_conf(portage_config):
    path = portage_config / "make.conf"
    path.write_text('CFLAGS="-O2"\nUSE="X \\\n  -kde"\nMAKEOPTS="-j4"\n')
    assert set_config.set_make_conf("USE", add=["kde"], remove=["-kde", "X"])
    text = path.read_text()
    assert set_config.MakeConf(str(path)).read_property("USE") in (["kde"], "kde")
    assert 'CFLAGS="-O2"\n' in text and 'MAKEOPTS="-j4"\n' in text


def test_run_as_script(portage_config):
    """this is how it runs with sudo, options may start with a dash"""
    path = portage_config / "package.use"
    options = set_config.command_options(file=str(path), name="app-editors/nano", add=["-nls", "debug"], remove=["nls"])
    command = [sys.executable, "-I", set_config.__file__]
    subprocess.run(command + options, check=True, timeout=30)
    assert body(path) == ["app-editors/nano -nls debug"]
    options = set_config.command_options(file="/etc/passwd", name="a/b", add=["c"])
    assert subprocess.run(command + options, capture_output=True, timeout=30).returncode == 1


def test_new_comment(portage_config):
    path = portage_config / "package.mask"
    path.write_text("# mine\n=a/a-1\n")
    set_config.set_user_config(str(path), add=["=a/b-1"], comment="breaks\nmy app")
    set_config.set_user_config(str(path), add=["=a/c-1"])
    # portage uses the lines above an atom, up to an empty one, as the reason
    assert path.read_text() == "# mine\n=a/a-1\n\n# breaks my app\n=a/b-1\n\n=a/c-1\n"
    set_config.set_user_config(str(path), remove=["=a/b-1"])
    assert path.read_text() == "# mine\n=a/a-1\n\n=a/c-1\n"


def test_comment_for_an_existing_entry(portage_config):
    path = portage_config / "package.use"
    path.write_text("a/a x\na/b y\n")
    set_config.set_user_config(str(path), name="a/b", add=["z"], comment="needed")
    assert path.read_text() == "a/a x\n# needed\na/b y z\n"


def test_shared_comment_is_kept(portage_config):
    path = portage_config / "package.mask"
    path.write_text("# both\n=a/a-1\n=a/b-1\n")
    set_config.set_user_config(str(path), remove=["=a/a-1"])
    assert path.read_text() == "# both\n=a/b-1\n"
