#!/usr/bin/env python3

'''
    Porthole password dialog
    Asks the user for the password that a command needs

    Copyright (C) 2003 - 2009 Fredrik Arnerup, Daniel G. Taylor
    Brian Dolbec, Tommy Iorns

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

from gettext import gettext as _

from gi.repository import Gtk

from porthole import config
from porthole.utils.utils import SUDO_PREFIX, split_root_prefix


def ask_password(command, parent=None):
    """ Pops up a dialog asking for the users password.
        Returns None if it was cancelled """
    dialog = Gtk.Dialog(title=_("Password Required"),
                        transient_for=parent or config.Mainwindow,
                        modal=True, destroy_with_parent=True)
    dialog.add_button(_("_Cancel"), Gtk.ResponseType.CANCEL)
    box = dialog.get_content_area()
    box.set_spacing(10)
    dialog.set_border_width(10)
    prefix, short_command = split_root_prefix(command)
    if prefix == SUDO_PREFIX:
        text = _("'sudo -p Password: ' requires your user password to perform the command:\n'%s'") % short_command
    elif prefix == 'sudo ':
        text = _("'sudo: ' requires your user password to perform the command:\n'%s'") % short_command
    elif command.startswith('su -c '):
        text = _("'su' requires the root password to perform the command:\n'%s'") % command[len('su -c '):]
    elif command.startswith('su '):
        text = _("'su' requires the root password to perform the command:\n'%s'") % command[len('su '):]
    else:
        text = _("Password Required to perform the command:\n'%s'") % command
    label = Gtk.Label(label=text)
    # the dialog should not get larger than the screen for a long command
    label.set_line_wrap(True)
    label.set_max_width_chars(80)
    window = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                                propagate_natural_height=True, max_content_height=300)
    window.add(label)
    box.pack_start(window, True, True, 0)
    hbox = Gtk.Box()
    entry = Gtk.Entry()
    entry.set_visibility(False)  # password mode
    entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    entry.connect("activate", lambda widget: dialog.response(Gtk.ResponseType.OK))
    hbox.pack_start(Gtk.Label(label=_("Password: ")), False, False, 0)
    hbox.pack_start(entry, True, True, 0)
    box.pack_start(hbox, True, True, 0)
    box.show_all()
    entry.grab_focus()
    result = dialog.run()
    password = entry.get_text() if result == Gtk.ResponseType.OK else None
    dialog.destroy()
    return password
