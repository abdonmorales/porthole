#!/usr/bin/env python3

"""
    Porthole needed by view
    Lists the installed packages that depend on a package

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

from gi.repository import Gtk

from porthole.backends import portage_lib
from porthole.views.commontreeview import CommonTreeView

# when the dependencies are needed
KINDS = {"RDEPEND": _("Running"), "PDEPEND": _("Running"), "IDEPEND": _("Installing"),
         "DEPEND": _("Building"), "BDEPEND": _("Building")}


class NeededByView(CommonTreeView):
    """ The installed packages that depend on the selected package """
    def __init__(self, action_callback):
        CommonTreeView.__init__(self)
        self.action_callback = action_callback
        self.model = Gtk.ListStore(str, str, str)  # ebuild, when it is needed, dependency
        self.set_model(self.model)
        for number, title in enumerate([_("Package"), _("Needed for"), _("Dependency")]):
            column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=number)
            column.set_resizable(True)
            column.set_sort_column_id(number)
            self.append_column(column)
        self.connect("row-activated", self.on_row_activated)

    def fill(self, package):
        """ List the packages that depend on package """
        self.model.clear()
        if not package.get_installed():
            self.model.append([_("Not installed"), "", ""])
            return
        dependents = portage_lib.get_dependents(package.full_name)
        for ebuild, dependency, keys in dependents:
            kinds = dict.fromkeys(KINDS[key] for key in keys)  # each one once
            self.model.append([ebuild, ", ".join(kinds), dependency])
        if not dependents:
            self.model.append([_("None"), "", ""])

    def on_row_activated(self, treeview, path, column):
        """ Show the package that was double-clicked in the main window """
        name = portage_lib.get_full_name(self.model[path][0])
        if name:
            self.action_callback("show package", {"full_name": name, "caller": "NeededByView"})
