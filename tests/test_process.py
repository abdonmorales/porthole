"""Tests for running commands in the pseudo terminal."""

import os
import threading
import time

import pytest

pytest.importorskip("gi")


def run(command, password=None, timeout=15):
    from porthole.readers.process_reader import ProcessOutputReader, spawn

    done = threading.Event()
    reader = ProcessOutputReader(done.set)
    if password:
        reader.password_callback = lambda: reader.write(password + "\n")
    reader.start()
    reader.start_process(*spawn(command, os.environ.copy()))
    # take the output like the terminal does, the reader waits if there is too much
    output = ''
    end = time.monotonic() + timeout
    while not done.wait(0.02) and time.monotonic() < end:
        output += reader.take_string()
    finished = done.is_set()
    reader.die = True
    reader.join()
    assert finished
    return reader.exit_status, output + reader.take_string()


def test_output_and_exit_status():
    status, output = run("tty; echo hé; exit 3")
    assert status == 3
    assert output.startswith("/dev/pts/") and "hé" in output


def test_all_output_is_read():
    status, output = run("seq 50000")
    assert status == 0
    assert output.split() == [str(number) for number in range(1, 50001)]


def test_password_prompt(monkeypatch):
    from porthole.readers import process_reader

    # test_security.py tests who may ask for it
    monkeypatch.setattr(process_reader, "asks_for_password", lambda process, fd: True)
    status, output = run("printf 'Password: ' >/dev/tty; stty -echo </dev/tty; read x </dev/tty; echo got $x", "sécret")
    assert status == 0
    assert "got sécret" in output


def test_background_process_does_not_block():
    start = time.monotonic()
    assert "x" in run("sleep 60 & echo x")[1]
    assert time.monotonic() - start < 10
