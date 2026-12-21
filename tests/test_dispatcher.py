"""Tests for the dispatcher, which runs callbacks of threads in the main loop."""

import threading

import pytest

pytest.importorskip("gi")


def test_dispatcher_runs_callbacks_in_main_thread_and_in_order():
    from gi.repository import GLib

    from porthole.utils.dispatcher import Dispatcher

    loop = GLib.MainLoop()
    calls = []

    def callback(first, number, last=None):
        calls.append((first, number, last, threading.current_thread() is threading.main_thread()))
        if number == 99:
            loop.quit()

    dispatch = Dispatcher(callback, "arg", last="end")

    def run():
        for number in range(100):
            dispatch(number)

    GLib.timeout_add_seconds(10, loop.quit)
    thread = threading.Thread(target=run)
    thread.start()
    loop.run()
    thread.join()
    assert calls == [("arg", number, "end", True) for number in range(100)]
