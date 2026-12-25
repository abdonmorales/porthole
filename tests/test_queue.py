"""Tests for the parts of the terminal queue that do not need a window."""

import datetime
import json

import pytest

pytest.importorskip("gi")

COMMANDS = [{"name": "nano", "command": "emerge app-editors/nano", "sender": "test"}]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "queue.json"


def open_queue(path):
    from porthole.terminal.saved_queue import SavedQueue

    return SavedQueue(str(path))


def test_save_and_load(path):
    queue = open_queue(path)
    assert queue.load() == []
    queue.save(COMMANDS)
    assert path.stat().st_mode & 0o777 == 0o600
    queue.close()
    queue = open_queue(path)
    assert queue.load() == COMMANDS
    queue.save([])
    assert not path.exists()
    assert queue.load() == []


def test_second_porthole_does_not_use_it(path):
    first = open_queue(path)
    first.save(COMMANDS)
    second = open_queue(path)
    assert second.load() == []
    second.save([])
    assert first.load() == COMMANDS


@pytest.mark.parametrize("content", [
    "", "{", "[]", "null", '{"format": 2, "commands": []}', '{"format": 1, "commands": 3}',
    '{"format": 1, "commands": [1, {"name": "x"}, {"name": 1, "command": "x", "sender": "x"}]}',
])
def test_damaged_file(path, content):
    path.write_text(content)
    path.chmod(0o600)
    assert open_queue(path).load() == []


def test_file_that_others_can_write(path):
    path.write_text(json.dumps({"format": 1, "commands": COMMANDS}))
    path.chmod(0o600)
    queue = open_queue(path)
    assert queue.load() == COMMANDS
    path.chmod(0o666)
    assert queue.load() == []


def test_next_time():
    from porthole.terminal.queue_timer import next_time

    now = datetime.datetime(2026, 12, 31, 22, 30, 10)
    assert next_time(23, 0, now) == datetime.datetime(2026, 12, 31, 23, 0)
    assert next_time(22, 30, now) == datetime.datetime(2027, 1, 1, 22, 30)


def test_timer():
    from porthole.terminal.queue_timer import QueueTimer

    calls = []
    timer = QueueTimer(lambda: calls.append("start"), lambda: calls.append("pause"))
    now = datetime.datetime(2026, 12, 25, 20, 0)
    hour = datetime.timedelta(hours=1)
    timer.set((22, 0), (6, 0), now)
    assert "22:00" in timer.describe() and "06:00" in timer.describe()
    assert timer.check(now + hour) and calls == []
    assert timer.check(now + 2 * hour) and calls == ["start"]
    assert timer.check(now + 3 * hour) and calls == ["start"]
    assert not timer.check(now + 10 * hour) and calls == ["start", "pause"]
    # the computer was suspended all night
    timer.set((22, 0), (6, 0), now)
    assert not timer.check(now + 12 * hour)
    assert calls == ["start", "pause", "pause"]
    assert not timer.is_set() and timer.describe() == ""
