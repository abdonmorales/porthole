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
    from porthole.readers.process_reader import password_tools

    tools = password_tools(10, tree(*processes), ME)
    assert any(not children for children in tools.values()) is expected


@pytest.mark.parametrize("command, processes, trusted, expected", [
    # {pid: (session, runs as another user)}, the first one is the command
    ("doas emerge a/b", {10: (10, False)}, False, True),
    ('sudo -p "Password: " emerge a/b', {10: (10, False), 12: (12, True), 13: (5, True)}, False, True),
    # doas waits until the command is done, or it is replaced by the command
    ("doas emerge a/b", {10: (10, False), 12: (10, True)}, False, False),
    ("doas emerge a/b", {10: (10, True)}, False, False),
    # it is not possible to find the command that su runs
    ("su -c 'emerge a/b'", {10: (10, False)}, False, False),
    ("su -c set_config.py", {10: (10, False)}, True, True),
    ("doas emerge a/b", {10: (10, False), 10 ** 7: (5, True)}, False, False),
])
def test_password_when_proc_hides_processes(monkeypatch, command, processes, trusted, expected):
    import pty
    import termios
    from types import SimpleNamespace

    from porthole.readers import process_reader

    def getsid(pid):
        if pid not in processes:
            raise ProcessLookupError
        return processes[pid][0]

    def kill(pid, number):
        assert number == 0
        if processes[pid][1]:
            raise PermissionError

    monkeypatch.setattr(process_reader, "read_processes", dict)
    monkeypatch.setattr(process_reader, "last_pid", lambda: max(processes))
    monkeypatch.setattr(os, "getsid", getsid)
    monkeypatch.setattr(os, "kill", kill)
    process = SimpleNamespace(pid=10, args=["sh", command], poll=lambda: None)
    master, slave = pty.openpty()
    try:
        assert not process_reader.asks_for_password(process, master, trusted)  # the terminal would show it
        attributes = termios.tcgetattr(slave)
        attributes[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attributes)
        assert process_reader.asks_for_password(process, master, trusted) is expected
        attributes[3] &= ~termios.ICANON
        termios.tcsetattr(slave, termios.TCSANOW, attributes)
        assert process_reader.asks_for_password(process, master, trusted) is trusted
    finally:
        os.close(master)
        os.close(slave)


def look_at_tools(monkeypatch, steps, hidden=False):
    """returns the finished tools after every step"""
    from types import SimpleNamespace

    from porthole.readers import process_reader

    reader = process_reader.ProcessOutputReader(None)
    reader.process = SimpleNamespace(pid=10)
    result = []
    monkeypatch.setattr(process_reader, "CHECK_INTERVAL", 0)
    monkeypatch.setattr(os, "getuid", lambda: ME)
    monkeypatch.setattr(os.path, "exists", lambda path: False)
    monkeypatch.setattr(process_reader, "is_hidden", lambda pid: hidden)
    for step in steps:
        monkeypatch.setattr(process_reader, "read_processes", lambda step=step: tree(*step))
        monkeypatch.setattr(process_reader, "command_started", lambda pid, step=step: step)
        reader.check_tools()
        result.append(sorted(reader.finished_tools))
    return result


def test_command_that_has_ended(monkeypatch):
    """a program that it left behind could read the password while the tool ends"""
    waiting = [SHELL, (11, 10, "doas", 0, 0)]
    helper = [*waiting, (12, 11, "unix_chkpwd", 0, 0)]
    running = [*waiting, (13, 11, "emerge", 0, 0)]
    second = [SHELL, (14, 10, "doas", 0, 0)]
    assert look_at_tools(monkeypatch, [waiting, helper, waiting, helper[:2], running, running, waiting, second]) == [
        [], [], [], [], [], [11], [11], [11]]
    assert look_at_tools(monkeypatch, [False, True, False, True, True, False], hidden=True) == [
        [], [], [], [], [10], [10]]
    # the command replaces pkexec
    waiting = [SHELL, (11, 10, "pkexec", ME, 0), (12, 11, "polkit-agent-he", 0, 0)]
    assert look_at_tools(monkeypatch, [waiting, waiting, [SHELL, (11, 10, "emerge", 0, 0)], [SHELL]]) == [
        [], [], [11], [11]]


def test_no_password_for_a_command_that_has_ended(monkeypatch):
    import pty
    import termios
    from types import SimpleNamespace

    from porthole.readers import process_reader

    monkeypatch.setattr(os, "getuid", lambda: ME)
    monkeypatch.setattr(process_reader, "read_processes", lambda: tree(SHELL, (11, 10, "doas", 0, 0)))
    reader = process_reader.ProcessOutputReader(None)
    reader.process = SimpleNamespace(pid=10)
    reader.fd, slave = pty.openpty()
    try:
        attributes = termios.tcgetattr(slave)
        attributes[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attributes)
        assert reader.waiting_for_password()
        reader.finished_tools.add(11)
        assert not reader.waiting_for_password()
    finally:
        os.close(slave)
        reader.close()


@pytest.mark.parametrize("command, expected", [
    ('sudo -p "Password: " emerge app-misc/foo', True),
    ("doas emerge app-misc/foo", True),
    ("emerge --sync && /usr/bin/doas eix-update", True),
    ("sh -c 'sudo-rs id'", True),
    ("su", True),
    ("emerge --pretend app-admin/sudo", False),
    ("emerge --pretend =app-admin/doas-6.8.2", False),
    ("emerge --search su-exec", False),
])
def test_commands_that_ask_for_a_password(command, expected):
    """the ebuilds that emerge --pretend reads could start sudo"""
    from porthole.readers.process_reader import PASSWORD_COMMAND

    assert (PASSWORD_COMMAND.search(command) is not None) is expected


def test_last_pid():
    from porthole.readers.process_reader import last_pid

    process = subprocess.Popen(["true"])
    assert last_pid() >= process.pid
    process.wait()


def test_directory_of_the_user_is_private(tmp_path, monkeypatch):
    from porthole.startup import writable_dir

    monkeypatch.setenv("HOME", str(tmp_path))
    path = writable_dir("/proc/porthole", "log")
    assert path == str(tmp_path / ".porthole" / "log") and os.path.isdir(path)
    assert (tmp_path / ".porthole").stat().st_mode & 0o777 == 0o700


def test_debug_output(monkeypatch):
    """it can have text from an ebuild, that must not control the terminal"""
    import io

    from porthole.utils import debug

    monkeypatch.setattr(debug, "stderr", io.StringIO())
    monkeypatch.setattr(debug, "debug_target", "ALL")
    debug._dprint("a\x1b]52;c;eA==\x07\x9b1m\u202eé\n\tb")
    assert debug.stderr.getvalue() == "a\\x1b]52;c;eA==\\x07\\x9b1m\\u202eé\n\tb\n"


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
