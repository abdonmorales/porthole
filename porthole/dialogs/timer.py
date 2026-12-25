#!/usr/bin/env python3

"""
    Porthole queue timer dialog
    Asks when the terminal queue has to start and pause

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

import gi

gi.require_version('Gtk', '3.0')
from gettext import gettext as _

from gi.repository import GObject, Gtk


class TimerDialog(Gtk.Dialog):
    """ Sets the times to start and to pause the terminal queue """
    def __init__(self, parent, timer):
        Gtk.Dialog.__init__(self, title=_("Queue Timer"), transient_for=parent, modal=True,
                            destroy_with_parent=True, resizable=False)
        self.add_button("gtk-cancel", Gtk.ResponseType.CANCEL)
        self.add_button("gtk-ok", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        grid = Gtk.Grid(row_spacing=6, column_spacing=6, border_width=12)
        now = datetime.datetime.now()
        self.start = TimeSetting(grid, 0, _("_Start the queue at"), timer.start_at, now)
        self.pause = TimeSetting(grid, 1, _("_Pause the queue at"), timer.pause_at, now)
        if not timer.is_set():
            self.start.check.set_active(True)
        note = Gtk.Label(label=_("The queue waits until it is time to start it. A command that is running at the time "
                                 "to pause will finish, but the next one does not start.\n\n"
                                 "Porthole has to stay open until then. If a command needs your password and you have "
                                 "not entered it before, it will wait for it."),
                         wrap=True, max_width_chars=50, xalign=0, margin_top=6)
        grid.attach(note, 0, 2, 4, 1)
        self.get_content_area().add(grid)
        self.show_all()


class TimeSetting:
    """ A row in the dialog, a check button and the time """
    def __init__(self, grid, row, label, time, now):
        self.check = Gtk.CheckButton(label=label, use_underline=True, active=bool(time))
        self.hour = self.number(23, (time or now + datetime.timedelta(hours=1)).hour)
        self.minute = self.number(59, time.minute if time else 0)
        grid.attach(self.check, 0, row, 1, 1)
        grid.attach(self.hour, 1, row, 1, 1)
        grid.attach(Gtk.Label(label=":"), 2, row, 1, 1)
        grid.attach(self.minute, 3, row, 1, 1)
        for widget in (self.hour, self.minute):
            self.check.bind_property("active", widget, "sensitive", GObject.BindingFlags.SYNC_CREATE)

    def number(self, maximum, value):
        button = Gtk.SpinButton.new_with_range(0, maximum, 1)
        button.set_wrap(True)
        button.set_orientation(Gtk.Orientation.VERTICAL)
        button.connect("output", self.show_two_digits)
        button.set_value(value)
        return button

    def show_two_digits(self, button):
        button.set_text("%02d" % button.get_value_as_int())
        return True

    def get(self):
        """ returns the (hour, minute), or None if it is not enabled """
        if not self.check.get_active():
            return None
        for widget in (self.hour, self.minute):
            widget.update()  # use what was typed
        return self.hour.get_value_as_int(), self.minute.get_value_as_int()


def ask_times(parent, timer):
    """ Let the user change the timer, returns False if it was cancelled """
    dialog = TimerDialog(parent, timer)
    accepted = dialog.run() == Gtk.ResponseType.OK
    if accepted:
        timer.set(dialog.start.get(), dialog.pause.get())
    dialog.destroy()
    return accepted
