#!/usr/bin/env python3

"""
    Porthole use flags view
    Shows and changes the use flags of a package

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

from porthole import db
from porthole.backends import portage_lib
from porthole.backends.utilities import abs_list, filter_flags, get_reduced_flags
from porthole.utils import utils
from porthole.views.commontreeview import CommonTreeView

ACTIVE, FLAG, DESCRIPTION, SAVED = range(4)


def changed_flags(flags, active):
    """returns the flags that differ from the active ones, as they are written in
    package.use. flags is a dictionary {flag: True if it has to be enabled}"""
    return [flag if enabled else '-' + flag for flag, enabled in flags.items() if enabled != (flag in active)]

def opposite_flags(flags):
    """returns the flags that have to be removed when these flags are added"""
    return [flag[1:] if flag.startswith('-') else '-' + flag for flag in flags]


class UseFlagsView(Gtk.Box):
    """ A list with the use flags of an ebuild and buttons to save the changes """
    def __init__(self, changed_callback):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.changed_callback = changed_callback
        self.package = None
        self.ebuild = None
        self.model = Gtk.ListStore(bool, str, str, bool)
        self.view = CommonTreeView()
        self.view.set_model(self.model)
        toggle = Gtk.CellRendererToggle()
        toggle.connect("toggled", self.on_toggled)
        self.view.append_column(Gtk.TreeViewColumn(_("Enabled"), toggle, active=ACTIVE))
        for title, number in ((_("Use flag"), FLAG), (_("Description"), DESCRIPTION)):
            column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=number)
            column.set_resizable(True)
            column.set_sort_column_id(number)
            self.view.append_column(column)
        self.view.set_search_column(FLAG)
        scroller = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        scroller.add(self.view)
        self.pack_start(scroller, True, True, 0)
        self.label = Gtk.Label(xalign=0, margin_start=6)
        self.save_button = Gtk.Button(label=_("_Save to package.use"), use_underline=True)
        self.save_button.connect("clicked", self.save)
        self.reset_button = Gtk.Button(label=_("_Reset"), use_underline=True)
        self.reset_button.connect("clicked", lambda button: self.fill(self.package, self.ebuild))
        buttons = Gtk.Box(spacing=6, border_width=3)
        buttons.pack_start(self.label, True, True, 0)
        buttons.pack_end(self.save_button, False, False, 0)
        buttons.pack_end(self.reset_button, False, False, 0)
        self.pack_start(buttons, False, False, 0)
        self.show_all()

    def clear(self):
        self.package = self.ebuild = None
        self.model.clear()
        self.update()

    def fill(self, package, ebuild):
        """ Show the use flags of the ebuild that the user can change """
        self.clear()
        self.package, self.ebuild = package, ebuild
        if package and ebuild:
            hidden, masked, forced = portage_lib.get_cpv_use(ebuild)[1:]
            flags = filter_flags(abs_list(package.get_properties(ebuild).get_use_flags()), hidden, masked, forced)
            active = get_reduced_flags(ebuild)
            for flag in sorted(dict.fromkeys(flags)):
                enabled = flag in active
                self.model.append([enabled, flag, portage_lib.get_use_flag_description(flag, package.full_name) or "",
                                   enabled])
        self.update()

    def get_changes(self):
        """ returns the flags that the user has changed, e.g. ['X', '-nls'] """
        return changed_flags({row[FLAG]: row[ACTIVE] for row in self.model},
                             [row[FLAG] for row in self.model if row[SAVED]])

    def on_toggled(self, renderer, path):
        self.model[path][ACTIVE] = not self.model[path][ACTIVE]
        self.update()

    def update(self):
        """ Update everything that depends on the changes """
        changes = self.get_changes()
        if self.ebuild and not len(self.model):
            self.label.set_text(_("There are no use flags to change."))
        else:
            self.label.set_text(" ".join(changes))
        self.reset_button.set_sensitive(bool(changes))
        self.save_button.set_sensitive(bool(changes) and (utils.is_root() or utils.can_gksu()))

    def save(self, button):
        """ Write the changes to package.use """
        changes = self.get_changes()
        db.userconfigs.ask_and_set('USE', self.get_toplevel(), name=self.package.full_name, add=changes,
                                   remove=opposite_flags(changes), callback=self.changed_callback)
