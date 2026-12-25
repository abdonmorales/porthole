"""Tests for things that come from ebuilds, or from the output of programs,
and that must not be trusted."""

import os
import shlex
import subprocess

import pytest

pytest.importorskip("gi")

ME = 1000


def tree(*processes):
    return {pid: (ppid, name, ruid, euid) for pid, ppid, name, ruid, euid in processes}


SHELL = (10, 1, "sh", ME, ME)


@pytest.mark.parametrize("processes, expected", [
    # they wait for the password
    ([(10, 1, "sudo", 0, 0)], True),
    ([SHELL, (11, 10, "sudo", 0, 0)], True),
    ([SHELL, (11, 10, "doas", ME, 0)], True),
    ([SHELL, (11, 10, "su", ME, 0)], True),
    ([SHELL, (11, 10, "pkexec", ME, 0), (12, 11, "polkit-agent-he", 0, 0)], True),
    # the command is running
    ([SHELL], False),
    ([SHELL, (11, 10, "sudo", 0, 0), (12, 11, "emerge", 0, 0)], False),
    ([SHELL, (11, 10, "emerge", 0, 0), (12, 11, "ebuild.sh", 250, 250)], False),
    # sudo with its use_pty option, which is the default
    ([SHELL, (11, 10, "sudo", 0, 0), (12, 11, "sudo", 0, 0), (13, 12, "emerge", 0, 0)], False),
    ([SHELL, (11, 10, "sudo", 0, 0), (12, 11, "sudo", 0, 0)], False),
    # a package that is being built asks for it
    ([SHELL, (11, 10, "sudo", 0, 0), (12, 11, "emerge", 0, 0), (13, 12, "su", 250, 0)], False),
    ([SHELL, (11, 10, "emerge", 0, 0), (12, 11, "su", 250, 0)], False),
    # a program that only has the name
    ([SHELL, (11, 10, "sudo", ME, ME)], False),
    # a different terminal
    ([SHELL, (21, 20, "sudo", 0, 0)], False),
])
def test_who_asks_for_the_password(processes, expected):
    from porthole.readers.process_reader import password_tool_waiting

    assert password_tool_waiting(10, tree(*processes), ME) is expected


def test_read_processes():
    from porthole.readers.process_reader import read_processes

    ppid, name, ruid, euid = read_processes()[os.getpid()]
    assert (ppid, ruid, euid) == (os.getppid(), os.getuid(), os.geteuid())


@pytest.mark.parametrize("command", [
    "printf 'Password: '; read -t 2 x; echo got $x",
    "stty -echo; printf 'Password: '; read -t 2 x; echo got $x",
])
def test_fake_password_prompt(command):
    from tests.test_process import run

    output = run("bash -c " + shlex.quote(command), "secret")[1]
    assert "Password: " in output and "secret" not in output


@pytest.mark.parametrize("value", [
    "X -kde", "$(touch pwned)", "`touch pwned`", 'a";touch pwned;"', "a'b", "a\\", 'a" b', "a\nb",
])
@pytest.mark.parametrize("quote", ['"', "'"])
def test_shell_variable(tmp_path, value, quote):
    from porthole.utils.utils import shell_variable

    command = shell_variable("USE", value, quote) + " printenv USE"
    result = subprocess.run(["/bin/sh", "-c", command], cwd=tmp_path, capture_output=True, text=True, timeout=10)
    assert result.stdout == value + "\n"
    assert os.listdir(tmp_path) == []


def test_shell_variable_looks_the_same():
    from porthole.utils.utils import shell_variable

    assert shell_variable("USE", "X -kde python_targets_python3_14") == 'USE="X -kde python_targets_python3_14"'
    assert shell_variable("ACCEPT_KEYWORDS", "~amd64", "'") == "ACCEPT_KEYWORDS='~amd64'"


@pytest.mark.parametrize("url, expected", [
    ("https://example.org/", True),
    ("file:///etc/passwd", False),
    ("/usr/share/applications/x.desktop", False),
    ("javascript:alert(1)", False),
    ("--help", False),
])
def test_links(prefs, monkeypatch, url, expected):
    from porthole.loaders import loaders

    opened = []
    monkeypatch.setattr(loaders, "start_browser", opened.append)
    loaders.load_web_page(url)
    assert opened == ([url] if expected else [])


def test_help_page(prefs, monkeypatch):
    from porthole.loaders import loaders

    opened = []
    monkeypatch.setattr(loaders, "start_browser", opened.append)
    assert loaders.load_help_page("index.html")
    assert opened[0].startswith("file:///") and opened[0].endswith("/help/index.html")


@pytest.mark.parametrize("command, expected", [
    ("emerge --nospinner --noreplace a/b", "emerge --resume"),
    ('sudo -p "Password: " env USE="x -y" ACCEPT_KEYWORDS=\'~amd64\' emerge --color y =a/b-1',
     'sudo -p "Password: " env USE="x -y" ACCEPT_KEYWORDS=\'~amd64\' emerge --resume'),
    ("doas emerge --update @world", "doas emerge --resume"),
    ("emerge --resume --skipfirst", "emerge --resume"),
    # these do not save a list of packages
    ("emerge --unmerge a/b", None),
    ("emerge -C a/b", None),
    ("emerge -p a/b", None),
    ("emerge --fetchonly a/b", None),
    ("emerge --sync", None),
    ("emerge-webrsync", None),
    ("emerge a/b && reboot", None),
    ("make", None),
])
def test_resume_command(prefs, command, expected):
    from porthole.utils.utils import resume_command

    assert resume_command(command) == (expected or command)


def test_su_command(prefs, monkeypatch):
    from porthole.utils import utils

    for su in ("su", "su -c"):
        monkeypatch.setattr(prefs.globals, "su", su)
        assert shlex.split(utils.su_command(["x", "a b", "-f"])) == ["su", "-c", "x 'a b' -f"]


def test_control_characters_in_preferences(tmp_path):
    from porthole._xml.xmlmgr import XMLManager

    path = str(tmp_path / "prefs.xml")
    dom = XMLManager(None)
    dom.additem("/window/history", "ls \x1b[A\x00é")
    dom.save(path)
    assert XMLManager(path).getitem("/window/history") == "ls [Aé"


@pytest.mark.parametrize("waiting, expected", [(True, ["secret\n"]), (False, [])])
def test_password_for_the_simple_terminal(prefs, monkeypatch, waiting, expected):
    """the command can stop waiting for the password while the dialog is open"""
    from types import SimpleNamespace

    from porthole.dialogs import password
    from porthole.sterminal import SimpleTerminal

    written = []
    monkeypatch.setattr(password, "ask_password", lambda command: "secret")
    reader = SimpleNamespace(write=written.append, waiting_for_password=lambda: waiting)
    SimpleTerminal.get_password(SimpleNamespace(command="sudo true", reader=reader))
    assert written == expected
