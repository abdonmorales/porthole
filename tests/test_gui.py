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
        output = run_and_wait(window, "bash -c 'printf \"sudo\\nPassword: \"; read -t 2 x; echo got $x'")
    finally:
        manager.password = None
        manager.window.hide()
    assert "Password: " in output and "secret" not in output and "****" not in output


def test_window_stays_usable_with_a_lot_of_output(window):
    from gi.repository import GLib

    ticks = []
    source = GLib.timeout_add(50, lambda: ticks.append(time.monotonic()) or True)
    output = run_and_wait(window, "seq 40000")
    GLib.source_remove(source)
    window.process_manager.window.hide()
    assert "40000" in output
    assert max(b - a for a, b in zip(ticks, ticks[1:], strict=False)) < 5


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
