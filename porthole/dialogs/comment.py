#!/usr/bin/env python3

"""
    Porthole comment dialog
    Asks for the comment that is written with a change in /etc/portage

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

import gi

gi.require_version('Gtk', '3.0')
from gettext import gettext as _

from gi.repository import Gtk, Pango


class CommentDialog(Gtk.Dialog):
    """ Shows a message, and an entry for an optional comment """
    def __init__(self, parent, message, button):
        Gtk.Dialog.__init__(self, title=_("Change the configuration"), transient_for=parent, modal=True,
                            destroy_with_parent=True)
        self.add_button("gtk-cancel", Gtk.ResponseType.CANCEL)
        self.add_button(button, Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        self.entry = Gtk.Entry(activates_default=True, width_chars=50)
        label = Gtk.Label(label=_("_Comment (optional):"), use_underline=True, mnemonic_widget=self.entry, xalign=0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=12)
        # a long word is wrapped too, or else the window could be wider than the screen
        box.pack_start(Gtk.Label(label=message, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                 max_width_chars=70, selectable=True), True, True, 6)
        box.pack_start(label, False, False, 0)
        box.pack_start(self.entry, False, False, 0)
        self.get_content_area().add(box)
        self.entry.grab_focus()
        self.show_all()


def ask_comment(parent, message, button="gtk-ok"):
    """ returns the comment, it can be empty, or None if the user cancelled """
    dialog = CommentDialog(parent, message, button)
    accepted = dialog.run() == Gtk.ResponseType.OK
    comment = " ".join(dialog.entry.get_text().split())
    dialog.destroy()
    return comment if accepted else None
