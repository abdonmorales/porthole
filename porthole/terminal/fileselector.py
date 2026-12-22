#!/usr/bin/env python3

"""
    ============
    | File Selector |
    -----------------------------------------------------------
    A graphical multipage notebook class
    -----------------------------------------------------------
    Copyright (C) 2003 - 2008 Fredrik Arnerup, Brian Dolbec,
    Daniel G. Taylor, Wm. F. Wheeler, Tommy Iorns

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

    -------------------------------------------------------------------------
    To use this program as a module:

        from fileselector import FileSel
"""


import os

from gi.repository import Gtk


class FileSel:
    """File selection dialog"""
    def __init__(self, title):
        self.title = title

    def run(self, parent, start_file, func, action=Gtk.FileChooserAction.SAVE, pattern=None):
        """Show the dialog until it is cancelled or func(filename) returns True.
           returns True if a file was selected."""
        dialog = Gtk.FileChooserDialog(title=self.title, transient_for=parent, modal=True, action=action)
        dialog.add_buttons(
            "gtk-cancel", Gtk.ResponseType.CANCEL,
            "gtk-ok", Gtk.ResponseType.OK,
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        if pattern:
            for name in (pattern, "*"):
                file_filter = Gtk.FileFilter()
                file_filter.set_name(name)
                file_filter.add_pattern(name)
                dialog.add_filter(file_filter)
        if start_file:
            if os.path.isdir(start_file):
                dialog.set_current_folder(start_file)
            else:
                folder = os.path.dirname(start_file)
                if folder:
                    dialog.set_current_folder(folder)
                if action == Gtk.FileChooserAction.SAVE:
                    dialog.set_current_name(os.path.basename(start_file))
        try:
            while dialog.run() == Gtk.ResponseType.OK:
                filename = dialog.get_filename()
                if filename:
                    dialog.hide()
                    if func(filename):
                        return True
            return False
        finally:
            dialog.destroy()
