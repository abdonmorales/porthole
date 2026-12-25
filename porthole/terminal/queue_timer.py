#!/usr/bin/env python3

"""
    Porthole terminal queue timer
    Starts and pauses the terminal queue at the times that the user has set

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

import datetime
from gettext import gettext as _

from gi.repository import GLib

from porthole.utils import debug

# The clock is compared every few seconds instead of using one long timeout,
# which would be late if the computer was suspended or if the clock was set.
CHECK_SECONDS = 5


def next_time(hour, minute, after):
    """returns the first time later than after at which a clock shows hour:minute"""
    time = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if time <= after:
        time += datetime.timedelta(days=1)
    return time


class QueueTimer:
    """Calls start() and pause() at the times that were set"""

    def __init__(self, start, pause):
        self.start = start
        self.pause = pause
        self.start_at = None
        self.pause_at = None
        self.source = None

    def set(self, start=None, pause=None, now=None):
        """start and pause are (hour, minute) tuples, or None to not do that"""
        now = now or datetime.datetime.now()
        self.start_at = next_time(*start, now) if start else None
        self.pause_at = next_time(*pause, self.start_at or now) if pause else None
        if self.is_set() and not self.source:
            self.source = GLib.timeout_add_seconds(CHECK_SECONDS, self.check)

    def is_set(self):
        return bool(self.start_at or self.pause_at)

    def check(self, now=None):
        """do what is due, returns False when there is nothing left to wait for"""
        now = now or datetime.datetime.now()
        # both can be due if the computer was suspended, then it is too late to start
        if self.pause_at and now >= self.pause_at:
            debug.dprint("QUEUE_TIMER: check(); time to pause the queue")
            self.start_at = self.pause_at = None
            self.pause()
        elif self.start_at and now >= self.start_at:
            debug.dprint("QUEUE_TIMER: check(); time to start the queue")
            self.start_at = None
            self.start()
        if self.is_set():
            return True
        self.source = None
        return False

    def describe(self):
        """returns what will happen as a text for the user, '' if nothing will"""
        text = []
        if self.start_at:
            text.append(_("The queue will start at %s.") % format_time(self.start_at))
        if self.pause_at:
            text.append(_("The queue will pause at %s.") % format_time(self.pause_at))
        return " ".join(text)


def format_time(time):
    """returns the day and the time in the format of the user's locale"""
    return time.strftime("%a %x %H:%M")
