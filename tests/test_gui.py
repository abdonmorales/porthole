"""Starts porthole and uses the main window, needs a display and a Gentoo system."""

import time

import pytest


@pytest.fixture(scope="module")
def window(prefs):
    from gi.repository import Gtk

    if not Gtk.init_check(None)[0]:
        pytest.skip("no display")
    from porthole import backends, db

    if not backends.portage_lib.get_allnodes():
        pytest.skip("there is no package tree")
    from porthole.mainwindow import MainWindow

    prefs.main.show_nag_dialog = False
    window = MainWindow()
    wait_for(lambda: db.db.list and not db.db.db_thread_running, 120)
    run_for(1)
    yield window
    window.mainwindow.destroy()


@pytest.fixture(autouse=True)
def no_exceptions(monkeypatch):
    """PyGObject only prints the exceptions of signal handlers"""
    import sys

    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    yield
    assert not errors


def run_for(seconds):
    from gi.repository import Gtk

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.01)


def wait_for(condition, seconds=30):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timeout"
        run_for(0.05)


def text(view):
    return view.get_text(view.get_start_iter(), view.get_end_iter(), True)


def select(window, category, name):
    window.select_category_package(category, name, window.widget["view_filter"].get_active())
    run_for(0.3)


def dialogs(window):
    from gi.repository import Gtk

    return [w for w in Gtk.Window.list_toplevels() if w.get_visible() and w is not window.mainwindow]


def test_select_package(window):
    select(window, "sys-apps", "portage")
    book = window.packagebook
    assert book.package.full_name == "sys-apps/portage"
    assert "sys-apps/portage" in text(book.summary.buffer)
    assert window.widget["btn_unmerge"].get_sensitive()
    for page in range(1, 6):
        book.notebook.set_current_page(page)
        run_for(0.2)
    assert "/usr/bin/emerge" in text(book.installed_files)
    assert "EAPI=" in text(book.ebuild)
    assert len(book.deps_view.model) > 1
    book.notebook.set_current_page(0)


def test_dependencies_load_when_expanded(window):
    select(window, "app-editors", "vim")
    view = window.packagebook.deps_view
    window.packagebook.notebook.set_current_page(1)
    run_for(0.2)
    model = view.model
    pending = []
    model.foreach(lambda m, path, iter: pending.append(path) if m.get_value(iter, m.column["pending"]) else None)
    for path in pending[:3]:
        view.expand_to_path(path)
        view.expand_row(path, False)
        assert not model.get_value(model.get_iter(path), model.column["pending"])
        child = model.iter_children(model.get_iter(path))
        assert child and model.get_value(child, model.column["depend"])
    window.packagebook.notebook.set_current_page(0)


def test_change_the_category(window, monkeypatch):
    """the information about every package that was left in the list was loaded, for up to 20 seconds"""
    loaded = []
    set_package = window.packagebook.set_package
    monkeypatch.setattr(window.packagebook, "set_package",
                        lambda package: loaded.append(package.full_name) or set_package(package))
    for category, name in (("sys-apps", "portage"), ("sys-devel", "gcc"), ("sys-apps", "portage")):
        select(window, category, name)
    assert set(loaded) == {"sys-apps/portage", "sys-devel/gcc"}
    model = window.package_view.get_model()
    assert model.get_iter_first()
    window.widget["view_filter"].set_active(1)
    assert not window.package_view.get_model().get_iter_first()  # no category is selected in this view
    window.widget["view_filter"].set_active(0)
    run_for(0.3)
    assert window.current_cat_name["All"] == "sys-apps" and len(model) > 10


def test_packages_that_are_ready_later(window):
    """the ebuilds of a package took so long that it was shown without them"""
    from porthole.views.models import MODEL_ITEM

    select(window, "sys-apps", "portage")
    wait_for(lambda: not window.package_view.info_source)
    package = window.packagebook.package
    expected = package.get_versions()
    package.versions = package.best_ebuild = package.latest_ebuild = None
    row = next(row for row in window.package_view.get_model() if row[MODEL_ITEM["package"]] is package)
    recommended = row[MODEL_ITEM["recommended"]]
    package.versions = []
    row[MODEL_ITEM["recommended"]] = "masked"
    window.packages_ready({"sys-apps/portage", "a/missing"})
    wait_for(lambda: not window.package_view.update_source)
    assert row[MODEL_ITEM["recommended"]] == recommended != "masked"
    assert window.packagebook.package is package and package.get_versions() == expected


def test_long_description(window, monkeypatch):
    from porthole.backends.properties import Properties
    from porthole.views.models import MODEL_ITEM

    monkeypatch.setattr(Properties, "description", property(lambda self: "w" * 60000), raising=False)
    select(window, "sys-apps", "portage")
    wait_for(lambda: not window.package_view.info_source)
    assert {len(row[MODEL_ITEM["description"]]) for row in window.package_view.get_model()} == {303}


@pytest.mark.parametrize("view", range(1, 6))
def test_views(window, view):
    window.wtree.get_object("search_entry").set_text("portage")
    window.widget["view_filter"].set_active(view)
    wait_for(lambda: not window.reader_running)
    run_for(0.5)
    if view == 2:
        assert "sys-apps/portage" in window.pkg_list["Search"]["portage"]
    elif view > 2:
        name = ["Upgradable", "Deprecated", "Sets"][view - 3]
        assert window.loaded[name]
    window.widget["view_filter"].set_active(0)


def test_selection_survives_a_reload(window):
    from porthole import db

    select(window, "sys-apps", "portage")
    window.reload_db()
    wait_for(lambda: not db.db.db_thread_running and not window.reload)
    run_for(0.3)
    assert window.packagebook.package.full_name == "sys-apps/portage"


@pytest.mark.parametrize("name", ["about", "custom_run", "configure_porthole", "plugin_settings_activate"])
def test_dialogs(window, name):
    getattr(window, name)(None)
    run_for(0.3)
    found = dialogs(window)
    assert len(found) == 1
    found[0].destroy()


def test_advanced_emerge(window, monkeypatch):
    from porthole.advancedemerge import advemerge
    from porthole.utils import utils

    select(window, "sys-apps", "portage")
    commands = []
    dialog = advemerge.AdvancedEmergeDialog(window.packagebook.package, lambda *args: commands.append(args), None)
    # which version is the recommended one depends on the ebuild repository
    stable = [i for i, ver in enumerate(dialog.verList) if ver["stable"] and dialog.arch in ver["keywords"]]
    dialog.combobox.set_active(stable[-1])
    run_for(0.2)
    button, flag = dialog.ufList[0]
    button.set_active(not button.get_active())
    setting = flag if button.get_active() else "-" + flag
    monkeypatch.setattr(utils, "sudo_x_ok", True)
    dialog.is_root = False
    command = dialog.get_command()
    assert command.startswith('sudo -p "Password: " env USE="%s" emerge ' % setting)
    assert command.endswith(" =" + dialog.current_verInfo["name"])
    dialog.is_root = True
    dialog.ok_clicked(None)
    assert commands == [("portage", command.replace('sudo -p "Password: " env ', ""))]


def test_advanced_emerge_with_long_names(window, monkeypatch):
    """the flags and the slot are from the ebuild, the window has to fit on the screen"""
    from porthole.advancedemerge import advemerge
    from porthole.backends.properties import Properties

    select(window, "sys-apps", "portage")
    monkeypatch.setattr(Properties, "get_use_flags", lambda self: ["w" * 20000, "short"])
    monkeypatch.setattr(Properties, "get_slot", lambda self: "w" * 20000)
    dialog = advemerge.AdvancedEmergeDialog(window.packagebook.package, lambda *args: None, None)
    run_for(0.3)
    width = dialog.window.get_size().width
    assert [flag for button, flag in dialog.ufList] == ["w" * 20000, "short"]
    dialog.window.destroy()
    assert width < 1280


def test_advanced_emerge_without_a_version(window, monkeypatch):
    """portage can't use any of the ebuilds, the buttons raised errors"""
    from porthole.advancedemerge import advemerge
    from porthole.db.package import Package

    package = Package("a/b")
    monkeypatch.setattr(package, "get_versions", lambda include_masked=True: [])
    dialog = advemerge.AdvancedEmergeDialog(package, None, None)
    buttons = [dialog.wtree.get_object("okbutton1"), dialog.btnPkgUse, dialog.btnMakeConf, dialog.btnPkgKeywords]
    assert not any(button.get_sensitive() for button in buttons)
    dialog.wtree.get_object("cbVerbose").set_active(True)
    dialog.window.destroy()


def test_advanced_emerge_without_a_package(window):
    selection = window.package_view.get_selection()
    selection.unselect_all()
    window.adv_emerge_btn(None)
    assert not dialogs(window)


def test_search_again_while_the_descriptions_are_loading(window, monkeypatch):
    """there were two dialogs, and only one could be closed"""
    from porthole import db

    monkeypatch.setattr(db.db, "load_descriptions", lambda: None)
    monkeypatch.setattr(db.db, "desc_loaded", False)
    window.load_descriptions_list()
    window.load_descriptions_list()
    assert len(dialogs(window)) == 1
    window.desc_dialog_response(None, None)
    assert not dialogs(window)


def test_save_log_in_the_queue_tab(window, monkeypatch):
    manager = window.process_manager
    run_and_wait(window, "echo it works")
    manager.show_queue()
    run_for(0.2)
    monkeypatch.setattr(manager, "check_buffer_saved", lambda buffer, save: None)
    manager.do_save_as(None)
    manager.window.hide()
    assert "it works" in text(manager.buffer_to_save)


def test_run_command(window):
    manager = window.process_manager
    window.setup_command("test", "echo it works; emerge --version", run_anyway=True)
    run_for(0.3)
    wait_for(lambda: manager.task_completed)
    run_for(0.3)
    assert "it works" in text(manager.term.view_buffer[0])
    manager.window.hide()


def run_and_wait(window, command):
    manager = window.process_manager
    window.setup_command("test", command, run_anyway=True)
    run_for(0.3)
    wait_for(lambda: manager.task_completed)
    run_for(0.3)
    return text(manager.term.view_buffer[0])


def test_output_does_not_get_the_password(window):
    """a package that prints a prompt must not get the password"""
    window.setup_command("test", "true", run_anyway=True)
    run_for(0.5)
    manager = window.process_manager
    manager.password = "secret"
    try:
        output = run_and_wait(window, "bash -c 'printf \"sudo \\nPassword: \"; read -t 2 x; echo got $x'")
    finally:
        manager.password = None
        manager.window.hide()
    assert "Password: " in output and "secret" not in output and "****" not in output


@pytest.mark.parametrize("finished_tools, exit_status, forgotten", [
    (set(), 1, True),
    ({1}, 1, False),  # the command failed, not the password
    (set(), 0, False),
])
def test_wrong_password_is_forgotten(window, monkeypatch, finished_tools, exit_status, forgotten):
    """it was used for all the commands after it, until the account was locked"""
    manager = window.process_manager
    monkeypatch.setattr(manager, "password", "wrong")
    monkeypatch.setattr(manager, "update", lambda: True)
    monkeypatch.setattr(manager.process_queue, "done", lambda result: None)
    monkeypatch.setattr(manager.reader, "finished_tools", finished_tools)
    monkeypatch.setattr(manager.reader, "exit_status", exit_status)
    monkeypatch.setattr(manager, "password_process", manager.reader.process)
    manager.process_done()
    assert (manager.password is None) is forgotten


def test_password_that_is_too_late(window, monkeypatch):
    """the command stopped waiting for the password while the dialog was open"""
    from porthole.readers import process_reader
    from porthole.terminal import terminal

    waiting = [True]

    def ask_password(*args):
        waiting.clear()
        return "secret"

    monkeypatch.setattr(process_reader, "asks_for_password", lambda *args: bool(waiting))
    monkeypatch.setattr(terminal, "ask_password", ask_password)
    output = run_and_wait(window, "bash -c 'printf \"sudo \\nPassword: \"; read -t 2 x; echo got $x'")
    window.process_manager.window.hide()
    assert not waiting  # it did ask
    assert "got" in output and "secret" not in output and "****" not in output
    assert window.process_manager.password is None


def test_window_stays_usable_with_a_lot_of_output(window):
    from gi.repository import GLib

    ticks = []
    source = GLib.timeout_add(50, lambda: ticks.append(time.monotonic()) or True)
    output = run_and_wait(window, "seq 40000")
    GLib.source_remove(source)
    window.process_manager.window.hide()
    assert "40000" in output
    assert max(b - a for a, b in zip(ticks, ticks[1:], strict=False)) < 5


def test_output_that_takes_long_to_show(window, monkeypatch):
    """it is added in small parts, but all of it before the command is done"""
    from porthole.terminal import terminal

    monkeypatch.setattr(terminal, "TIME_SLICE", 0.002)
    lines = run_and_wait(window, "seq 3000").splitlines()
    window.process_manager.window.hide()
    assert [line.split()[-1] for line in lines[1:3001]] == [str(number) for number in range(1, 3001)]
    assert "completed" in lines[3001]


def test_command_that_is_added_before_all_output_is_shown(window, monkeypatch, tmp_path):
    """the last command was started again, because it was not running anymore"""
    from porthole.terminal import terminal

    log = tmp_path / "log"
    manager = window.process_manager
    with monkeypatch.context() as patch:
        patch.setattr(terminal, "TIME_SLICE", -1)  # no time to show anything
        window.setup_command("first", "echo first | tee -a '%s'" % log, run_anyway=True)
        wait_for(lambda: log.exists() and not manager.reader.process_running, 30)
        run_for(0.3)
        assert not manager.task_completed
        window.setup_command("second", "echo second >> '%s'" % log, run_anyway=True)
        run_for(0.3)
    wait_for(lambda: "second" in log.read_text(), 60)
    run_for(0.5)
    window.process_manager.window.hide()
    assert log.read_text().split() == ["first", "second"]


def test_output_without_an_end(window, monkeypatch, tmp_path):
    """the oldest lines are removed, the numbers of the other ones stay the same"""
    from porthole.terminal import notebook

    run_and_wait(window, "true")
    monkeypatch.setattr(notebook, "BLOCK_SIZE", 100000)
    manager = window.process_manager
    manager.clear_buffer(None)
    term = manager.term
    term.notebook.set_current_page(term.notebook.page_num(term.process_tab))
    output = run_and_wait(window, "for i in $(seq 9000); do echo line $i; [ $((i % 9)) = 0 ] && echo warning: $i; done; true")
    process, warnings = output.splitlines(), text(term.view_buffer[1]).splitlines()
    assert 1000 < len(process) < 9000 and "too much output" in process[0]
    numbers = [int(line.split()[0]) for line in process[1:]]
    assert numbers == list(range(numbers[0], numbers[0] + len(numbers))) and numbers[0] == term.removed_lines[0] + 2
    lines = {line.split()[0]: line for line in process[1:]}
    visible = [line for line in warnings if line.split()[0] in lines]
    assert visible and all(lines[line.split()[0]] == line for line in visible)
    # it still shows the end
    wait_for(lambda: term.is_at_bottom(0), 10)
    assert term.auto_scroll[0]
    # it stays where the user has moved it
    run_for(1.1)
    term.vadjustment[0].set_value(term.vadjustment[0].get_value() - 2000)
    run_and_wait(window, "seq 500")
    assert not term.auto_scroll[0] and not term.is_at_bottom(0)
    log = tmp_path / "log"
    manager.filename, manager.buffer_num, manager.buffer_to_save = str(log), 0, term.view_buffer[0]
    assert manager.save_buffer()
    assert "too much output" in log.read_text().splitlines()[0]
    manager.clear_buffer(None)
    assert term.removed_lines == [0] * 4 and not any(term.block_marks)
    term.auto_scroll[0] = True
    manager.window.hide()


@pytest.mark.parametrize("command, char, count", [
    ("head -c 200000 /dev/zero | tr '\\0' x", "x", 200000),
    # the terminal waits for the end of a title or a color
    ("printf '\\033]0;'; head -c 6000 /dev/zero | tr '\\0' x", "x", 6000 - 4094),
    ("printf '\\033['; head -c 6000 /dev/zero | tr '\\0' 1", "1", 6000 - 4096),
    # lots of colors in one line
    ("for i in $(seq 750); do printf '\\033[31m.\\033[32m.\\033[33m.\\033[34m.'; done", ".", 3000),
])
def test_lines_without_an_end(window, command, char, count):
    """a line is split if it would take minutes to show it"""
    output = run_and_wait(window, command + "; echo; echo THE_END")
    window.process_manager.window.hide()
    lines = [line.partition(" ")[2] for line in output.splitlines()[1:] if "THE_END" not in line and "***" not in line]
    assert "THE_END" in output
    assert sum(line.count(char) for line in lines) == count
    assert max(map(len, lines)) <= (65536 if char != "." else 1000)


@pytest.mark.parametrize("command, expected", [
    ("printf '\\rdoas (me) password: '; sleep 0.5; echo", "doas (me) password: "),
    ("for i in 1 2 3 4 5; do printf '\\rstep %s of 5' $i; sleep 0.15; done; echo", "step 5 of 5"),
    ("printf 'one\\rtwo\\n'", "two"),
])
def test_line_that_is_overwritten(window, command, expected):
    """it was shown without its first characters, and a prompt was not found"""
    output = run_and_wait(window, command)
    window.process_manager.window.hide()
    assert output.splitlines()[-2].partition(" ")[2] == expected


def test_number_of_packages(window):
    manager = window.process_manager
    assert manager.extract_num(">>> Emerging (2 of 5) sys-libs/zlib-1.3::gentoo") == 3
    # python does not convert a string with that many digits
    assert manager.extract_num(">>> Emerging (1 of %s) sys-libs/zlib-1.3::gentoo" % ("9" * 5000)) == 0


@pytest.mark.parametrize("depends", [
    "||", "foo?", "!bootstrap?", "!bootstrap? ( a/b ( a/b", "( " * 3000 + "a/b" + " )" * 3000, "(" * 3000,
])
def test_broken_dependencies(window, monkeypatch, depends):
    from porthole.packagebook import depends as module

    select(window, "sys-apps", "portage")
    book = window.packagebook
    monkeypatch.setattr(module, "get_depends", lambda *args: depends.split())
    book.deps_view.fill_depends_tree(book.deps_view, book.package, book.summary.ebuild)
    model = book.deps_view.get_model()
    assert model[len(model) - 1][model.column["depend"]] == "Unknown"


def test_upgrade_updates(window, monkeypatch):
    """--noreplace without --update would skip the packages"""
    from porthole import config

    monkeypatch.setattr(config.Prefs.emerge, "noreplace", True)
    monkeypatch.setattr(config.Prefs.emerge, "update", False)
    select(window, "sys-apps", "portage")
    package = window.packagebook.package
    monkeypatch.setattr(package, "is_upgradable", lambda: 1)
    assert window.emerge_options(package).endswith("--update ")
    monkeypatch.setattr(package, "is_upgradable", lambda: 0)
    assert "--update" not in window.emerge_options(package)


def test_resume(window):
    queue = window.process_manager.process_queue
    window.setup_command("test", "true emerge a/b", run_anyway=True)
    wait_for(lambda: window.process_manager.task_completed)
    run_for(0.3)
    column = queue.queue_model.column["command"]
    queue.queue_model.set_value(queue.process_iter, column, "emerge a/b")
    queue.change_to_resume()
    assert queue.get_command() == "emerge a/b"  # there was nothing to resume yet
    queue.merge_started = True
    queue.change_to_resume(" --skipfirst")
    assert queue.get_command() == "emerge --resume --skipfirst"
    window.process_manager.window.hide()


@pytest.fixture
def queue(window):
    """an empty queue that is paused"""
    manager = window.process_manager
    queue = manager.get_queue()
    wait_for(lambda: manager.task_completed and queue.task_completed)
    queue.pause()
    queue.clear()
    yield queue
    queue.queue_timer.set()
    queue.clear()
    queue.restart()
    wait_for(lambda: manager.task_completed and queue.task_completed)
    manager.window.hide()


def commands(queue):
    return [command["command"] for command in queue.pending_commands()]


def add(window, *commands):
    for command in commands:
        window.setup_command("test", command, run_anyway=True)


def test_queue_button(window, queue):
    button = window.wtree.get_object("btn_queue")
    assert button.get_stock_id() == "gtk-media-pause"
    add(window, "true 1", "true 2")
    assert "2 commands" in button.get_child().get_tooltip_text()
    button.emit("clicked")
    run_for(0.2)
    start, pause, timer, separator, show = window.queue_menu.get_children()
    assert start.get_sensitive() and not pause.get_sensitive()
    window.queue_menu.popdown()
    start.activate()
    wait_for(lambda: not commands(queue))
    run_for(0.3)
    assert button.get_stock_id() == "gtk-media-play"
    assert "empty" in button.get_child().get_tooltip_text()


def test_paused_commands_stay_when_the_window_is_closed(window, queue):
    add(window, "true 1")
    window.process_manager.window.hide()
    assert not window.process_manager.window_visible
    add(window, "true 2")
    assert window.process_manager.window_visible
    assert commands(queue) == ["true 1", "true 2"]


def test_queue_timer(window, queue, monkeypatch):
    import datetime

    from porthole.dialogs import timer as dialogs_timer
    from porthole.terminal import term_queue

    queue.restart()

    def answer(dialog):
        dialog.start.check.set_active(True)
        dialog.start.hour.set_value(3)
        dialog.start.minute.set_value(5)
        dialog.pause.check.set_active(True)
        dialog.pause.hour.set_value(2)
        run_for(0.1)
        return -5  # OK

    monkeypatch.setattr(dialogs_timer.TimerDialog, "run", answer)
    assert term_queue.ask_times is dialogs_timer.ask_times
    queue.timer()
    timer = queue.queue_timer
    assert queue.queue_paused
    assert (timer.start_at.hour, timer.start_at.minute, timer.pause_at.hour) == (3, 5, 2)
    assert timer.start_at < timer.pause_at < timer.start_at + datetime.timedelta(days=1)
    add(window, "true timer")
    window.process_manager.window.hide()
    assert timer.check(timer.start_at - datetime.timedelta(seconds=1))
    assert commands(queue) == ["true timer"]
    assert timer.check(timer.start_at)
    assert window.process_manager.window_visible
    wait_for(lambda: not commands(queue))
    assert not queue.queue_paused
    assert not timer.check(timer.pause_at)
    assert queue.queue_paused


def test_killed_command_is_not_kept(window, queue):
    queue.restart()
    add(window, "sleep 50", "true 2")
    run_for(0.5)
    assert commands(queue) == ["sleep 50", "true 2"]
    window.process_manager.kill_process()
    wait_for(lambda: queue.task_completed)
    assert commands(queue) == ["true 2"]
    # it waits for the user, and does not start the killed command again
    run_for(0.5)
    assert queue.task_completed and queue.killed_id
    queue.start(True)
    wait_for(lambda: not commands(queue))


def test_continue_while_a_killed_command_ends(window, queue):
    queue.restart()
    add(window, "trap 'sleep 1; exit' INT; sleep 50", "true 2")
    run_for(0.5)
    window.process_manager.kill_process()
    assert not queue.task_completed
    queue.start(True)
    wait_for(lambda: not commands(queue) and queue.task_completed)


def test_dialogs_with_a_long_command(window, queue, monkeypatch):
    """they were higher than the screen, without a way to reach the password entry"""
    from gi.repository import GLib, Gtk

    from porthole.dialogs.password import ask_password

    sizes = []

    def cancel():
        for dialog in Gtk.Window.list_toplevels():
            if isinstance(dialog, Gtk.Dialog) and dialog.get_visible():
                sizes.append(dialog.get_size())
                dialog.response(Gtk.ResponseType.CANCEL)
                return False
        return True

    command = "emerge --update " + " ".join("dev-python/some-package%d" % number for number in range(500))
    GLib.timeout_add(300, cancel)
    assert ask_password(command, window.mainwindow) is None
    monkeypatch.setattr(window.saved_queue, "load", lambda: [
        {"name": "x", "command": command, "sender": "x"} for number in range(20)])
    monkeypatch.setattr(window.saved_queue, "save", lambda commands: None)
    GLib.timeout_add(300, cancel)
    window.restore_queue()
    assert len(sizes) == 2
    assert all(width < 1000 and height < 700 for width, height in sizes), sizes


def test_sync_with_an_endless_file(window, monkeypatch):
    """portage would read it until the memory is full"""
    from porthole import mainwindow
    from porthole.backends import portagelib, portdb

    def check():
        raise portdb.RepositoryError("profiles/package.mask")

    messages = []
    old = portagelib.settings.portdb
    monkeypatch.setattr(portagelib, "check_repositories", check)
    monkeypatch.setattr(mainwindow, "message_dialog", lambda *args: messages.append(args[-1]))
    window.sync_callback()
    portagelib.reload_portage()
    assert messages == ["profiles/package.mask"] and portagelib.settings.portdb is old


def test_queue_is_restored(window, queue, monkeypatch):
    from gi.repository import Gtk

    from porthole import mainwindow

    questions = []
    answer = Gtk.ResponseType.YES
    monkeypatch.setattr(mainwindow, "message_dialog", lambda *args: questions.append(args[-1]) or answer)
    add(window, "true 1", "true 2")
    saved = window.saved_queue.load()
    assert [command["command"] for command in saved] == ["true 1", "true 2"]
    # as if porthole had crashed
    monkeypatch.setattr(queue, "changed_callback", None)
    queue.clear()
    queue.restart()
    monkeypatch.undo()
    monkeypatch.setattr(mainwindow, "message_dialog", lambda *args: questions.append(args[-1]) or answer)
    window.restore_queue()
    assert "true 1\ntrue 2" in questions[0]
    assert queue.queue_paused
    assert queue.pending_commands() == saved
    # it is empty after they were run
    queue.restart()
    wait_for(lambda: not commands(queue))
    assert window.saved_queue.load() == []
    queue.pause()
    add(window, "true 3")
    answer = Gtk.ResponseType.NO
    window.restore_queue()
    assert window.saved_queue.load() == []


def test_needed_by(window):
    from gi.repository import Gtk

    select(window, "sys-libs", "glibc")
    book = window.packagebook
    book.notebook.set_current_page(5)
    run_for(0.2)
    rows = [tuple(row) for row in book.needed_by_view.model]
    assert len(rows) > 5
    assert all(row[1] and "sys-libs/glibc" in row[2] for row in rows)
    name = rows[0][0]
    book.needed_by_view.row_activated(Gtk.TreePath(0), book.needed_by_view.get_column(0))
    run_for(0.5)
    assert name.startswith(book.package.full_name + "-")
    book.notebook.set_current_page(0)


def test_changelog(window, monkeypatch):
    from porthole.loaders import changelog

    loads = []

    def download(url):
        loads.append(url)
        if len(loads) == 1:
            raise OSError("no network")
        return FEED

    monkeypatch.setattr(changelog, "download", download)
    monkeypatch.setattr(changelog, "read_git_log", lambda *args: "")
    select(window, "app-editors", "nano")
    book = window.packagebook
    view = book.changelog.view
    book.notebook.set_current_page(2)
    wait_for(lambda: "no network" in text(view))
    book.reset_tabs()
    book.notebook.set_current_page(0)
    book.notebook.set_current_page(2)
    wait_for(lambda: "add 9.4" in text(view))
    assert "app-editors/nano" in loads[1]
    assert "log/app-editors/nano" in text(view)
    book.reset_tabs()
    book.notebook.set_current_page(0)
    book.notebook.set_current_page(2)
    assert "add 9.4" in text(view) and len(loads) == 2
    book.notebook.set_current_page(0)


FEED = b"""<feed xmlns='http://www.w3.org/2005/Atom'><title>x</title><entry>
<title>app-editors/nano: add 9.4</title><updated>2026-12-18T23:29:57Z</updated>
<author><name>A. Developer</name><email>a@example.org</email></author>
<published>2026-12-17T23:29:57Z</published>
<content type='text'>
Closes: https://bugs.gentoo.org/1
</content></entry></feed>"""


def test_etc_update_plugin(window, queue):
    plugin = window.plugin_manager.get_plugin("etc-update")
    assert plugin.is_installed
    plugin.event("enable")
    window.plugin_menu.get_children()[0].activate()
    assert "/usr/sbin/etc-update" in commands(queue)[0]
    plugin.event("disable")
    assert not window.plugin_menu.get_children()


@pytest.fixture
def sent(window, monkeypatch):
    """the commands that would have been run"""
    from porthole import config

    sent = []
    monkeypatch.setattr(window, "setup_command", lambda name, command, *args: sent.append((name, command)) or True)
    monkeypatch.setattr(window, "is_root", True)
    monkeypatch.setattr(config.Prefs.emerge, "pretend", False)
    return sent


def test_emerge_several_packages(window, sent, monkeypatch):
    from gi.repository import Gdk, Gtk

    from porthole.views.package import MODEL_ITEM

    monkeypatch.setattr(window, "accept_masked", lambda items, callback: callback())
    select(window, "sys-apps", "portage")
    view = window.package_view
    selection = view.get_selection()
    model = view.get_model()
    paths = [row.path for row in model if row[MODEL_ITEM["package"]].full_name in ("sys-apps/portage", "sys-apps/sed")]
    for path in paths:
        selection.select_path(path)
    assert [package.full_name for package in view.get_selected_packages()] == ["sys-apps/portage", "sys-apps/sed"]
    window.emerge_btn(None)
    name, command = sent.pop()
    assert name == "portage, sed"
    assert command.startswith("emerge ") and command.endswith(" --keep-going sys-apps/portage sys-apps/sed")
    window.unmerge_btn(None)
    assert sent.pop()[1].endswith(" sys-apps/portage sys-apps/sed")

    # a right click keeps the selection, and its menu is for all of them
    shown = []
    monkeypatch.setattr(Gtk.Menu, "popup_at_pointer", lambda menu, event: shown.append(menu))
    area = view.get_cell_area(paths[0], view.get_column(0))
    event = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
    event.button.window = view.get_bin_window()
    event.button.button = 3
    event.button.x, event.button.y = area.x + 30, area.y + 5
    view.emit("button-press-event", event)
    run_for(0.1)
    assert shown == [view.popup_menu]
    assert selection.count_selected_rows() == 2
    view.popup_menuitems["pretend-emerge"].activate()
    assert " --pretend " in sent[-1][1] and sent[-1][1].endswith(" sys-apps/portage sys-apps/sed")
    select(window, "sys-apps", "portage")
    assert selection.count_selected_rows() == 1


def masked_package():
    """returns a masked package, and the Change to be able to emerge it"""
    from porthole import db
    from porthole.db import masked

    for name, package in sorted(db.db.categories["app-misc"].items()):
        change = masked.find_change(package)
        if change:
            return package.full_name, change
    pytest.skip("there is no such package")


@pytest.mark.parametrize("accept", [True, False])
def test_accept_masked(window, sent, monkeypatch, accept):
    from porthole import db, mainwindow
    from porthole.backends import portage_lib

    name, expected = masked_package()
    messages = []
    changes = []
    masked = [True]

    def ask(parent, message, button):
        messages.append(message)
        return "why" if accept else None

    def change(mytype, callback, **kwargs):
        changes.append((mytype, kwargs))
        masked.clear()
        callback()

    monkeypatch.setattr(mainwindow, "ask_comment", ask)
    monkeypatch.setattr(db.userconfigs, "set_user_config", change)
    status = portage_lib.get_masking_status
    monkeypatch.setattr(portage_lib, "get_masking_status", lambda cpv: status(cpv) if masked else [])
    window.emerge_packages([db.db.get_package(name)])
    assert expected.ebuild in messages[0]
    if accept:
        assert changes == [(mytype, dict(args, comment="why")) for mytype, args in expected.configs]
        assert sent[0][1].endswith(" " + name)
    else:
        assert not changes and not sent
    wait_for(lambda: not window.reader_running)


def test_masked_versions(prefs):
    from types import SimpleNamespace

    from porthole.backends import portage_lib
    from porthole.db.masked import find_change

    status = {"a/b-1": ["keyword"], "a/b-2": ["mask", "keyword"], "a/b-3": ["EXAMPLE license(s)"], "a/b-9999": ["no keyword"]}
    package = SimpleNamespace(full_name="a/b", get_best_ebuild=lambda: "", get_versions=lambda: list(status))
    keyword = "~" + portage_lib.get_arch()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(portage_lib, "get_masking_status", status.get)
        assert find_change(package).configs == [("KEYWORDS", {"name": "a/b", "add": [keyword]})]
        assert find_change(package, "a/b-2").configs == [
            ("KEYWORDS", {"ebuild": "=a/b-2", "add": [keyword]}), ("UNMASK", {"add": ["=a/b-2"]})]
        assert find_change(package, "a/b-3") is None
        assert find_change(package, "a/b-9999").configs == [("KEYWORDS", {"ebuild": "=a/b-9999", "add": ["**"]})]


def test_testing_versions_are_marked(window):
    from types import SimpleNamespace

    from porthole.backends import portage_lib

    arch = portage_lib.get_arch()
    for keywords, version in (([arch], "1.2"), (["~" + arch], "~1.2"), (["~other"], "1.2")):
        properties = SimpleNamespace(get_keywords=lambda keywords=keywords: keywords)
        package = SimpleNamespace(get_properties=lambda ebuild, properties=properties: properties)
        assert window.package_view.mark_testing(package, "a/b-1.2") == version
        assert window.package_view.mark_testing(package, "") == ""


def search(window, term):
    window.wtree.get_object("search_entry").set_text(term)
    window.package_search(None)
    wait_for(lambda: window.search_thread is None, 120)
    return {package.full_name for package in window.pkg_list["Search"].get(term, {}).values()}


def test_search_filters(window):
    from porthole import db
    from porthole.readers.search import parse_search

    assert parse_search("a  b") == ("a  b", [])
    assert parse_search("std::string is:nice") == ("std::string is:nice", [])
    assert parse_search("edit use:X is:Installed") == ("edit", [("is", "installed"), ("use", "X")])
    found = search(window, "sys-apps is:installed")
    assert "sys-apps/portage" in found or not found
    found = search(window, "portage use:rsync-verify is:installed")
    assert found == {"sys-apps/portage"}
    assert all(db.db.get_package(name).get_installed() for name in found)
    assert "sys-apps/portage" not in search(window, "portage is:masked")
    assert "sys-apps/portage" in search(window, "portage arch:~amd64")
    assert search(window, "portage arch:nothing") == set()

    entry = window.wtree.get_object("search_entry")
    entry.set_text("vim")
    window.add_search_filter(None, entry, "is:installed")
    assert entry.get_text() == "vim is:installed"
    entry.set_text("")
    window.widget["view_filter"].set_active(0)
    wait_for(lambda: not window.reader_running)


def test_use_flags_tab(window, monkeypatch):
    from porthole import db

    select(window, "app-editors", "vim")
    book = window.packagebook
    book.notebook.set_current_page(6)
    run_for(0.3)
    view = book.use_flags_view
    assert len(view.model) and all(row[1] for row in view.model)
    assert not view.save_button.get_sensitive()
    flag, enabled = view.model[0][1], view.model[0][0]
    view.on_toggled(None, "0")
    assert view.get_changes() == ["-" + flag if enabled else flag]
    assert view.reset_button.get_sensitive()
    calls = []
    monkeypatch.setattr(db.userconfigs, "ask_and_set", lambda *args, **kwargs: calls.append((args, kwargs)))
    view.save(None)
    args, kwargs = calls[0]
    assert args[0] == "USE" and kwargs["name"] == "app-editors/vim"
    assert kwargs["add"] == view.get_changes()
    assert kwargs["remove"] == [flag if enabled else "-" + flag]
    view.reset_button.clicked()
    assert view.get_changes() == []
    book.notebook.set_current_page(0)


@pytest.mark.parametrize("response, comment", [(-5, "a b"), (-6, None)])
def test_comment_dialog(window, response, comment):
    from gi.repository import GLib

    from porthole.dialogs.comment import CommentDialog, ask_comment

    def answer():
        dialog = next(d for d in dialogs(window) if isinstance(d, CommentDialog))
        dialog.entry.set_text(" a  b ")
        dialog.response(response)

    GLib.timeout_add(100, answer)
    assert ask_comment(window.mainwindow, "message") == comment
