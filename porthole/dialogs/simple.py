#!/usr/bin/env python3

'''
    Porthole dialogs.simple Package
    Holds common dialog functions for Porthole

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor
    Brian Dolbec, Wm. F. Wheeler, Tommy Iorns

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


import gi

gi.require_version('Gtk', '3.0')
from gettext import gettext as _

from gi.repository import Gtk


def message_dialog(parent, message_type, buttons, text, extra_buttons=()):
    """ Show a modal message, returns the response.
        extra_buttons is a list of (label, response) tuples """
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=message_type,
                               buttons=buttons, text=text)
    for label, response in extra_buttons:
        dialog.add_button(label, response)
    result = dialog.run()
    dialog.destroy()
    return result


class CommonDialog(Gtk.Dialog):
    """ A common gtk Dialog class """
    def __init__(self, title, parent, message, callback, button):
        Gtk.Dialog.__init__(self, title=title, transient_for=parent,
                            modal=True, destroy_with_parent=True)
        self.add_button(str(button), 0)
        # add message
        text = Gtk.Label(label=message)
        text.set_padding(5, 5)
        text.show()
        self.get_content_area().pack_start(text, True, True, 0)
        # register callback
        if not callback:
            callback = self.__callback
        self.connect("response", callback)
        self.show_all()

    def __callback(self, widget, response):
        # If no callback is given, just remove the dialog when clicked
        self.destroy()

class YesNoDialog(CommonDialog):
    """ A simple yes/no dialog class """
    def __init__(self, title, parent = None,
                 message = None, callback = None):
        CommonDialog.__init__(self, title, parent, message,
                                           callback, _("_Yes"))
        # add "No" button
        self.add_button(_("_No"), 1)


class SingleButtonDialog(CommonDialog):
    """ A simple please wait dialog class """
    def __init__(self, title, parent = None, message = None,
                 callback = None, button = None, progressbar = False):
        CommonDialog.__init__(self, title, parent, message,
                                           callback, button)
        if progressbar:
            self.progbar = Gtk.ProgressBar(show_text=True)
            self.progbar.set_text(_("Loading"))
            self.progbar.show()
            self.get_content_area().add(self.progbar)

