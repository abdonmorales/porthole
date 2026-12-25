"""Tests for the commands and options that can be changed with a file."""

import pytest


@pytest.fixture
def load(prefs, tmp_path):
    from porthole.config.commands import Commands

    def load(*contents):
        names = []
        for number, content in enumerate(contents):
            path = tmp_path / str(number)
            path.write_text(content)
            names.append(str(path))
        return Commands(*names)
    return load


def test_defaults(load):
    commands = load()
    assert (commands.emerge, commands.unmerge) == ("emerge", "emerge --unmerge")
    assert commands.options("pretend", "verbose") == " --pretend --verbose "
    assert commands.sync == []


def test_files(load):
    commands = load("[commands]\nemerge = mine\n[options]\nnospinner =\nverbose = -v\n",
                    "[commands]\nemerge = my  wrapper\n[sync]\nMy Sync = mysync --all\n")
    assert commands.emerge == "my wrapper"
    assert commands.unmerge == "emerge --unmerge"
    assert commands.options("nospinner", "verbose") == " -v "
    assert commands.options("nospinner") == " "
    assert commands.sync == [["mysync --all", "My Sync"]]


def test_pretend_is_never_left_out(load):
    """without the option "Pretend" would merge or unmerge the package"""
    assert load("[options]\npretend =\n").options("pretend") == " --pretend "


def test_file_with_an_error(load):
    assert load("emerge = x\n").emerge == "emerge"


def test_options_of_the_preferences(prefs, load, monkeypatch):
    from porthole.utils import utils

    monkeypatch.setattr(prefs, "commands", load("[commands]\nemerge = my wrapper\n[options]\npretend = -n\n"))
    monkeypatch.setattr(prefs.emerge, "pretend", True)
    assert " -n " in prefs.emerge.get_string()
    assert utils.resume_command("my wrapper --verbose a/b").startswith("my wrapper --resume")
    assert utils.resume_command("emerge a/b") == "emerge --resume"
    assert utils.pretend_check("my wrapper -n a/b")
    assert not utils.pretend_check("my wrapper a/b")
