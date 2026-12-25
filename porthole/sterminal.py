#!/usr/bin/env python3

'''
    sterminal
    Runs a command without a user interface

    Copyright (C) 2003 - 2008  Brian Dolbec, Fredrik Arnerup and Daniel G. Taylor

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


# next, avoid a circular import and go direct
from porthole.readers.process_reader import ProcessOutputReader, spawn
from porthole.utils import debug, utils
from porthole.utils.dispatcher import Dispatcher


class SimpleTerminal:
    """Porthole's simple terminal to run a command without an interface
    """
    def __init__(self, command, need_output,  dprint_output='', callback=None):
        self.command = command
        # create the process reader
        self.reader = ProcessOutputReader(Dispatcher(self.cleanup), dprint_output)
        self.reader.record_output = need_output
        self.reader.password_callback = Dispatcher(self.get_password)
        # it only runs programs that belong to porthole, and there is no window to type in
        self.reader.trusted = True
        self.callback = callback
        # start the reader
        self.reader.start()

    def _run(self):
        debug.dprint("STERMINAL: _run(); command = %s" % self.command)
        self.reader.start_process(*spawn(self.command, utils.environment()))

    def get_password(self):
        """the command is waiting for a password, ask the user for it"""
        # imported here to avoid a circular import
        from porthole.dialogs.password import ask_password
        password = ask_password(self.command)
        if password is None:
            self.reader.write("\x03")  # control-C
        elif self.reader.waiting_for_password():  # it could have stopped while the dialog was open
            self.reader.write(password + "\n")

    def cleanup(self):
        """the command finished"""
        debug.dprint("STERMINAL: process finished, status %s" % self.reader.exit_status)
        self.reader.die = True
        if self.callback:
            self.callback()
