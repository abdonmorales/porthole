#!/usr/bin/env python3

"""
    Porthole saved terminal queue
    Keeps the commands that were not run yet in a file, to be able to run them
    after porthole was closed, or after a crash

    Copyright (C) 2026 Abdon Morales

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program; if not, write to the Free Software
    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
"""

import fcntl
import json
import os

from porthole.utils import debug

FORMAT = 1
KEYS = ("name", "command", "sender")


class SavedQueue:
    """The file with the commands that are left in the queue.

    Only one porthole at a time uses the file, any other one that the user
    starts gets no commands from it and does not change it."""

    def __init__(self, path):
        self.path = path
        self.saved = None
        self.lock = self.get_lock()

    def get_lock(self):
        """returns the locked file, or None if another porthole has locked it.
           The lock is gone when porthole ends, also when it crashes"""
        try:
            lock = open(self.path + ".lock", "a")
        except OSError as e:
            debug.dprint("SAVED_QUEUE: get_lock(); %s" % e)
            return None
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            debug.dprint("SAVED_QUEUE: get_lock(); in use by another porthole: %s" % e)
            lock.close()
            return None
        return lock

    def close(self):
        """let another porthole use the file"""
        if self.lock:
            self.lock.close()
            self.lock = None

    def load(self):
        """returns the saved commands, a list of dictionaries with the KEYS"""
        if not self.lock:
            return []
        try:
            with open(self.path, encoding="utf-8") as f:
                # the commands could be run as root, so nobody else may write them
                info = os.fstat(f.fileno())
                if info.st_uid != os.geteuid() or info.st_mode & 0o022:
                    debug.dprint("SAVED_QUEUE: load(); '%s' can be changed by another user" % self.path)
                    return []
                data = json.load(f)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            debug.dprint("SAVED_QUEUE: load(); %s" % e)
            return []
        if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("commands"), list):
            debug.dprint("SAVED_QUEUE: load(); unknown format")
            return []
        return [{key: entry[key] for key in KEYS} for entry in data["commands"]
                if isinstance(entry, dict) and all(isinstance(entry.get(key), str) for key in KEYS)]

    def save(self, commands):
        """replace the saved commands, there is no file if there are none"""
        if not self.lock or commands == self.saved:
            return
        temp = self.path + ".new"
        try:
            if commands:
                # a crash while it is written must not damage the old file
                fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                with open(fd, "w", encoding="utf-8") as f:
                    json.dump({"format": FORMAT, "commands": commands}, f, indent=1)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temp, self.path)
            elif os.path.lexists(self.path):
                os.remove(self.path)
        except OSError as e:
            debug.dprint("SAVED_QUEUE: save(); %s" % e)
            return
        self.saved = commands
