#! /usr/bin/env python3
'''
    Porthole dispatcher module
    Holds common debug functions for Porthole

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Brian Dolbec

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
'''

# Fredrik Arnerup <foo@stacken.kth.se>, 2004-12-19
# Brian Dolbec<dol-sen@telus.net>,2005-3-30

from gi.repository import GLib


class Dispatcher:
    """Send signals from a thread to the main (GUI) thread
    in a thread-safe manner"""
    def __init__(self, callback_func, *args, **kwargs):
        self.callback = callback_func
        self.callback_args = args
        self.callback_kwargs = kwargs

    def __call__(self, *args):
        """Emit signal from thread"""
        # GLib.idle_add() can be called from any thread, the callback is run by
        # the main loop in the order that the signals were emitted.
        GLib.idle_add(self.on_data, args, priority=GLib.PRIORITY_DEFAULT)

    def on_data(self, args):
        self.callback(*self.callback_args, *args, **self.callback_kwargs)
        return False  # run only once for each signal
