#!/usr/bin/env python3

'''
    Porthole Views
    The view filter classes

    Copyright (C) 2003 - 2008    Fredrik Arnerup, Daniel G. Taylor, Brian Dolbec,
    Brian Bockelman, Tommy Iorns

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
gi.require_version('Gdk', '3.0')
gi.require_version('Pango', '1.0')
from gettext import gettext as _

from gi.repository import Gdk, GLib, Gtk, Pango

from porthole import config, db
from porthole.backends import portage_lib, utilities
from porthole.utils import debug, utils
from porthole.views.commontreeview import CommonTreeView
from porthole.views.models import MODEL_ITEM, PackageModel

PACKAGES = 0
INSTALLED = 1
SEARCH = 2
UPGRADABLE = 3
DEPRECATED = 4
SETS = 5
MODEL_NAMES = ["All", "Installed", "Search", "Upgradable", "Deprecated", "Sets"]
GROUP_SELECTABLE = [UPGRADABLE, DEPRECATED , SETS]

class PackageView(CommonTreeView):
    """ Self contained treeview of packages """
    def __init__(self):
        """ Initialize """
        # the source id of populate_info(), and the row to do next
        self.info_source = None
        self.iter = None
        # the source id of update_next_package(), and the rows to do
        self.update_source = None
        self.changed_rows = []
        self.model = None
        self.current_view = None
        # initialize the treeview
        CommonTreeView.__init__(self)

        # create popup menu for rmb-click
        arch = "~" + portage_lib.get_arch()
        menu = Gtk.Menu()
        menuitems = {}
        menuitems["emerge"] = Gtk.MenuItem(label=_("Emerge"))
        menuitems["emerge"].connect("activate", self.emerge)
        menuitems["pretend-emerge"] = Gtk.MenuItem(label=_("Pretend Emerge"))
        menuitems["pretend-emerge"].connect("activate", self.emerge, True, None)
        menuitems["sudo-emerge"] = Gtk.MenuItem(label=_("Sudo Emerge"))
        menuitems["sudo-emerge"].connect("activate", self.emerge, None, True)
        menuitems["unmerge"] = Gtk.MenuItem(label=_("Unmerge"))
        menuitems["unmerge"].connect("activate", self.unmerge)
        menuitems["sudo-unmerge"] = Gtk.MenuItem(label=_("Sudo Unmerge"))
        menuitems["sudo-unmerge"].connect("activate", self.unmerge, True)
        menuitems["add-keyword"] = Gtk.MenuItem(label=_("Append with %s to package.keywords") % arch)
        menuitems["add-keyword"].connect("activate", self.add_keyword)
        menuitems["deselect_all"] = Gtk.MenuItem(label=_("De-Select all"))
        menuitems["deselect_all"].connect("activate", self.deselect_all)
        menuitems["select_all"] = Gtk.MenuItem(label=_("Select all"))
        menuitems["select_all"].connect("activate", self.select_all)

        for item in list(menuitems.values()):
            menu.append(item)
            item.show()

        self.popup_menu = menu
        self.popup_menuitems = menuitems
        self.dopopup = None
        self.event = None
        self.toggle = None

        # setup the treecolumn
        self._column = Gtk.TreeViewColumn(_("Packages"))
        self._column.set_resizable(True)
        self._column.set_min_width(10)
        self.append_column(self._column)
        self._column.set_sort_column_id(MODEL_ITEM["name"])
        # add checkbox column
        self._checkbox_column = Gtk.TreeViewColumn()
        self._checkbox_column.set_resizable(False)
        self.append_column(self._checkbox_column)
        # Setup the Installed Column
        self._installed_column = Gtk.TreeViewColumn(_("Installed"))
        self.append_column(self._installed_column)
        self._installed_column.set_resizable(True)
        self._installed_column.set_min_width(10)
        #self._installed_column.set_expand(False)
        self._installed_column.set_sort_column_id(MODEL_ITEM["installed"])
        # Setup the Latest Column
        self._latest_column = Gtk.TreeViewColumn(_("Recommended"))
        self.append_column(self._latest_column)
        self._latest_column.set_resizable(True)
        self._latest_column.set_min_width(10)
        #self._latest_column.set_expand(False)
        self._latest_column.set_sort_column_id(MODEL_ITEM["recommended"])
        # setup the packagesize column
        self._size_column = Gtk.TreeViewColumn(_("Download Size"))
        self.append_column(self._size_column)
        self._size_column.set_resizable(True)
        self._size_column.set_min_width(10)
        #self._size_column.set_expand(False)
        self._size_column.set_sort_column_id(MODEL_ITEM["size"])
        # setup the Description column
        self._desc_column = Gtk.TreeViewColumn(_("Description"))
        self.append_column(self._desc_column)
        self._desc_column.set_resizable(False)
        self._desc_column.set_min_width(10)
        self._desc_column.set_expand(True)

        self.clickable_columns = [
            self._column,
            self._installed_column,
            self._latest_column,
            self._size_column,
        ]

        # make it easier to read across columns
        self.set_rules_hint(True)

        # setup the treemodels
        self.view_model = {}
        for x in MODEL_NAMES:
            debug.dprint("VIEWS: initializing Package view_model: " + x)
            self.view_model[x] = PackageModel()
        self.view_model[MODEL_NAMES[SEARCH]].size = 0
        # set the view
        self.set_view(PACKAGES) # default view

        # to emerge several packages at once
        self.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        # connect to clicked event
        self.connect("cursor_changed", self._clicked)
        self.connect("button_press_event", self.on_button_press)
        # set default callbacks to nothing
        self.register_callbacks()
        debug.dprint("VIEWS: Package view initialized")

    def set_view(self, view):
        """ Set the current view """
        if self.current_view == view:
            return
        self.current_view = view
        self._init_view()
        self._set_model()

    def _init_view(self):
        """ Set the treeview column """
        self.stop_info()
        # clear the columns
        self._checkbox_column.clear()
        self._column.clear()
        self._size_column.clear()
        self._latest_column.clear()
        self._installed_column.clear()
        self._desc_column.clear()
        if self.current_view in GROUP_SELECTABLE:
            # add the toggle renderer
            check = Gtk.CellRendererToggle()
            self._checkbox_column.pack_start(check, expand = False)
            self._checkbox_column.add_attribute(check, "active", MODEL_ITEM["checkbox"])
            check.connect("toggled",self.on_toggled)
            self._checkbox_column.set_visible(True)
            # add the pixbuf renderer
            pixbuf = Gtk.CellRendererPixbuf()
            self._column.pack_start(pixbuf, expand = False)
            self._column.add_attribute(pixbuf, "pixbuf", MODEL_ITEM["icon"])

        else:
            self._checkbox_column.set_visible(False)
            # add the pixbuf renderer
            pixbuf = Gtk.CellRendererPixbuf()
            self._column.pack_start(pixbuf, expand = False)
            self._column.add_attribute(pixbuf, "pixbuf", MODEL_ITEM["icon"])
        # add the text renderer
        text = Gtk.CellRendererText()
        self._column.pack_start(text, expand = True)
        self._column.add_attribute(text, "text",MODEL_ITEM["name"])
        self._column.set_cell_data_func(text, self.cell_data_func, None)
        text_size = Gtk.CellRendererText()
        text_installed = Gtk.CellRendererText()
        text_latest = Gtk.CellRendererText()
        self._size_column.pack_start(text_size, expand = False)
        self._size_column.add_attribute(text_size, "text", MODEL_ITEM["size"])
        self._size_column.set_cell_data_func(text_size, self.cell_data_func, None)
        self._installed_column.pack_start(text_installed, expand = False)
        self._installed_column.add_attribute(text_installed, "text", MODEL_ITEM["installed"])
        self._installed_column.set_cell_data_func(text_installed, self.cell_data_func, None)
        self._latest_column.pack_start(text_latest, expand = False)
        self._latest_column.add_attribute(text_latest, "text", MODEL_ITEM["recommended"])
        self._latest_column.set_cell_data_func(text_latest, self.cell_data_func, None)
        #self._latest_column.set_sizing(Gtk.TreeViewColumnSizing.GROW_ONLY)
        #self._installed_column.set_sizing(Gtk.TreeViewColumnSizing.GROW_ONLY)
        #self._size_column.set_sizing(Gtk.TreeViewColumnSizing.GROW_ONLY)
        text_desc = Gtk.CellRendererText()
        self._desc_column.pack_start(text_desc, expand=False)
        self._desc_column.add_attribute(text_desc, 'text', MODEL_ITEM["description"])
        self._desc_column.set_cell_data_func(text_desc, self.cell_data_func, None)
        #self._desc_column.set_sizing(Gtk.TreeViewColumnSizing.GROW_ONLY)

        # set the last selected to nothing
        self._last_selected = None

    def stop_info(self):
        """ Stop adding the package info if it is not finished """
        for source in (self.info_source, self.update_source):
            if source:
                GLib.source_remove(source)
        self.info_source = self.update_source = None
        self.model = None
        self.iter = None
        self.changed_rows = []

    def clear(self):
        """ Clear current view """
        self.stop_info()
        CommonTreeView.clear(self)

    def cell_data_func(self, column, renderer, model, iter, data):
            """function to render the package name according
               to whether it is in the world file or not"""
            #full_name = model.get_value(iter,MODEL_ITEM["name"])
            color = model.get_value(iter, MODEL_ITEM["text_colour"])
            if model.get_value(iter, MODEL_ITEM["world"]):
                renderer.set_property("weight", Pango.Weight.BOLD)
            else:
                renderer.set_property("weight", Pango.Weight.NORMAL)
            if color:
                #if color == 'blue':
                renderer.set_property("foreground", color)
                #else:
                #    renderer.set_property("background", color)
            else:
                renderer.set_property("foreground-set", False)
                #renderer.set_property("background-set", False)
            #renderer.set_property("text", full_name)

    def _set_model(self):
        """ Set the correct treemodel for the current view """
        debug.dprint("VIEWS: Package_view._set_model(); changing to '" + MODEL_NAMES[self.current_view] + "' view model")
        self.set_model(self.view_model[MODEL_NAMES[self.current_view]])
        if self.current_view in [PACKAGES, SEARCH]:
            self.popup_menuitems["deselect_all"].hide()
            self.popup_menuitems["select_all"].hide()
            #self.enable_column_sort()
        else:
            #debug.dprint("VIEWS: Package_view._set_model(); changing to '" + MODEL_NAMES[self.current_view] + "' view")
            self.popup_menuitems["deselect_all"].show()
            self.popup_menuitems["select_all"].show()
            #debug.dprint("VIEWS: _set_model(); disabling column sort")
        self.enable_column_sort() #disable_column_sort()

    def register_callbacks(self, callback = None):
        """ Callback to MainWindow.
        Currently takes an action and possibly one argument and passes it or them
        back to the function specified when MainWindow called register_callbacks.
        Actions can be "emerge", "emerge pretend", "unmerge", "set path",
        "package changed" or "refresh".
        """
        self.mainwindow_callback = callback

    def on_button_press(self, treeview, event):
        debug.dprint("VIEWS: Handling PackageView button press event")
        self.event = event # save the event so we can access it in _clicked()
        if event.type != Gdk.EventType.BUTTON_PRESS:
            debug.dprint("VIEWS: Strange event type got passed to on_button_press() callback...")
            debug.dprint("VIEWS: event.type =  %s" %str(event.type))
        if event.button == 3: # secondary mouse button
            self.dopopup = True # indicate that the popup menu should be displayed.
        else:
            self.dopopup = False
        # Test to make sure something was clicked on:
        pathinfo = treeview.get_path_at_pos(int(event.x), int(event.y))
        if pathinfo == None:
            self.dopopup = False
            return True
        else:
            path, col, cellx, celly = pathinfo
            debug.dprint("VIEWS: pathinfo = %s" %str(pathinfo))
            #treeview.set_cursor(path, col, MODEL_ITEM["name"]) # Note: sets off _clicked again
            selection = treeview.get_selection()
            if self.dopopup and selection.count_selected_rows() > 1 and selection.path_is_selected(path):
                # the default is to select only this row
                self.dopopup = False
                self.show_group_popup()
                return True
        return False

    def show_group_popup(self):
        """ Show the menu for several selected packages """
        packages = self.get_selected_packages()
        installed = any(package.get_installed() for package in packages)
        root = utils.is_root()
        show = {"emerge": root, "sudo-emerge": not root and utils.can_sudo(), "pretend-emerge": True,
                "unmerge": root and installed, "sudo-unmerge": not root and utils.can_sudo() and installed,
                "add-keyword": False}
        for name, visible in show.items():
            self.popup_menuitems[name].set_visible(visible)
        self.popup_menu.popup_at_pointer(self.event)

    def on_toggled(self, widget, path):
        self.toggle = path
        debug.dprint("VIEWS: Toggle activated at path '%s'" % path)
        self.set_cursor(path) # sets off _clicked
        return True

    def add_keyword(self, widget):
        arch = "~" + portage_lib.get_arch()
        package = utils.get_treeview_selection(self, MODEL_ITEM["package"])
        debug.dprint("VIEWS: Package view add_keyword(); %s %s" % (package.full_name, arch))
        def callback():
            package.update_info()
            self.mainwindow_callback("refresh", {'caller': 'VIEWS: Package view add_keyword()'})
        db.userconfigs.ask_and_set('KEYWORDS', self.get_toplevel(), name=package.full_name, add=arch, callback=callback)

    def emerge(self, widget, pretend=None, sudo=None):
        emergestring = ['emerge']
        if pretend:
            emergestring.append('pretend')
        if sudo:
            emergestring.append('sudo')
        self.mainwindow_callback(emergestring, {'packages': self.get_selected_packages(), 'caller': 'VIEWS: Package view emerge()'})

    def unmerge(self, widget, sudo=None):
        if sudo:
            self.mainwindow_callback(["unmerge", "sudo"], {'packages': self.get_selected_packages(), 'caller': 'VIEWS: Package view unmerge()'})
        else:
            self.mainwindow_callback(["unmerge"], {'packages': self.get_selected_packages(), 'caller': 'VIEWS: Package view unmerge()'})

    def _clicked(self, treeview, *args):
        """ Handles treeview clicks """
        debug.dprint("VIEWS: Package view _clicked() signal caught")
        # get the selection
        package = utils.get_treeview_selection(treeview, MODEL_ITEM["package"])
        #debug.dprint("VIEWS: package = %s" % package.full_name)
        if not package or package.full_name == _("None"):
            self.toggle = None
            self.dopopup = False
            self.mainwindow_callback("package changed", {'package': None, 'caller': 'VIEWS: Package view _clicked()'})
            return False
        if self.toggle != None : # for upgrade view
            iter = self.get_model().get_iter(self.toggle)
            check = self.view_model[MODEL_NAMES[self.current_view]].get_value(iter, MODEL_ITEM["checkbox"])
            check = not check
            self.view_model[MODEL_NAMES[self.current_view]].set_value(iter, MODEL_ITEM["checkbox"], check)
            package.is_checked = check
            self.dopopup = False # don't popup menu if clicked on checkbox
            self.toggle = None
            return True # we've got it sorted
        else:
            self.mainwindow_callback("package changed", {'package': package, 'caller': 'VIEWS: Package view _clicked()'})
        self._last_selected = package.full_name

        #pop up menu if was rmb-click
        if self.dopopup:
            if utils.is_root():
                if package.get_best_ebuild() != package.get_latest_ebuild(): # i.e. no ~arch keyword
                    self.popup_menuitems["add-keyword"].show()
                else: self.popup_menuitems["add-keyword"].hide()
                installed = package.get_installed()
                havebest = False
                if installed:
                    self.popup_menuitems["unmerge"].show()
                    if package.get_best_ebuild() in installed:
                        havebest = True
                else:
                    self.popup_menuitems["unmerge"].hide()
                if havebest:
                    self.popup_menuitems["emerge"].hide()
                    self.popup_menuitems["pretend-emerge"].hide()
                else:
                    self.popup_menuitems["emerge"].show()
                    self.popup_menuitems["pretend-emerge"].show()
                self.popup_menuitems["sudo-emerge"].hide()
                self.popup_menuitems["sudo-unmerge"].hide()
            else:
                self.popup_menuitems["emerge"].hide()
                self.popup_menuitems["unmerge"].hide()
                if utils.can_gksu() and \
                        (package.get_best_ebuild() != package.get_latest_ebuild()):
                    self.popup_menuitems["add-keyword"].show()
                else:
                    self.popup_menuitems["add-keyword"].hide()
                installed = package.get_installed()
                havebest = False
                if installed and utils.can_sudo():
                    self.popup_menuitems["sudo-unmerge"].show()
                    if package.get_best_ebuild() in installed:
                        havebest = True
                else:
                    self.popup_menuitems["sudo-unmerge"].hide()
                if havebest:
                    self.popup_menuitems["sudo-emerge"].hide()
                    self.popup_menuitems["pretend-emerge"].hide()
                else:
                    if utils.can_sudo():
                        self.popup_menuitems["sudo-emerge"].show()
                    else:
                        self.popup_menuitems["sudo-emerge"].hide()
                    self.popup_menuitems["pretend-emerge"].show()
            self.popup_menu.popup_at_pointer(self.event)
            self.dopopup = False
            self.event = None
            return True

    def populate(self, packages, locate_name = None):
        """ Populate the current view with packages """
        debug.dprint("VIEWS: Populating package view")
        self.stop_info()
        if not packages:
            debug.dprint("VIEWS: clearing package view model")
            CommonTreeView.clear(self)
            return
        if locate_name:
            debug.dprint("VIEWS: Selecting " + str(locate_name))
        # get the right model
        model = self.get_model()
        if not model:
            debug.dprint("VIEWS: populate(); FAILED TO GET model!!!!!!")
            return
        self.disable_column_sort()
        CommonTreeView.clear(self)
        names = utilities.sort(list(packages.keys()))
        path = None
        locate_count = 0
        for name in names:
            #debug.dprint("VIEWS: PackageView.populate(); name = %s" %name)
            # go through each package
            iter = model.insert_before(None, None)
            model.set_value(iter,MODEL_ITEM["name"], name)
            if name != _("None"):
                model.set_value(iter, MODEL_ITEM["package"], packages[name])
                model.set_value(iter, MODEL_ITEM["checkbox"], (packages[name].is_checked))
                model.set_value(iter, MODEL_ITEM["world"], (packages[name].in_world))
                # is_dep_upgradable() is slow, populate_info() does the text colour
                model.set_value(iter, MODEL_ITEM["text_colour"], '')
                # get an icon for the package
                icon = utils.get_icon_for_package(packages[name])
                if icon:
                    model.set_value(iter, MODEL_ITEM["icon"],
                                    self.render_icon_pixbuf(icon, Gtk.IconSize.MENU))
            if locate_name:
                if name.split('/')[-1] == locate_name:
                    locate_count += 1
                    path = model.get_path(iter)
        if locate_count == 1: # found unique exact result - select it
            self.set_cursor(path)
        model.set_sort_column_id(MODEL_ITEM["name"], Gtk.SortType.ASCENDING)
        self.model = model
        self.iter = model.get_iter_first()
        self.info_source = GLib.idle_add(self.populate_info)

    def populate_info(self):
        """ Add the package info to the next row of the current view,
        returns False after the last one """
        model = self.model
        iter = self.iter
        if iter:
            package = model.get_value(iter, MODEL_ITEM["package"])
            if package:
                self.update_row(model, iter, package)
            self.iter = model.iter_next(iter)
            return True # will be called again
        # reached last iter
        self.info_source = None
        self.queue_draw()
        self.enable_column_sort()
        debug.dprint("VIEWS: populate_info(); Package info populated")
        return False # will not be called again

    def update_packages(self, names):
        """ Set the info again in the rows of these packages """
        model = self.get_model()
        for row in model or ():
            package = row[MODEL_ITEM["package"]]
            if package and package.full_name in names:
                package.forget_info()
                self.changed_rows.append((model, row.iter, package))
        if self.changed_rows and not self.update_source:
            self.update_source = GLib.idle_add(self.update_next_package)

    def update_next_package(self):
        """ Set the info in one of the changed rows, returns False after the last one """
        if self.changed_rows:
            self.update_row(*self.changed_rows.pop(0))
            return True # will be called again
        self.update_source = None
        return False

    def update_row(self, model, iter, package):
        """ Set the info about the package in its row, if it is possible to get it """
        try:
            self.set_package_info(model, iter, package)
        except Exception as e:  # e.g. an error in an ebuild, go on with the next one
            debug.dprint("VIEWS: update_row(): failed for '%s': %s: %s"
                         % (package.full_name, type(e).__name__, e))

    def set_package_info(self, model, iter, package):
        """ Set the info about the package in its row """
        upgradable = package.is_dep_upgradable()
        if upgradable == 1: # portage wants to upgrade
            model.set_value(iter, MODEL_ITEM["text_colour"], config.Prefs.views.upgradable_fg)
        elif upgradable == -1: # portage wants to downgrade
            model.set_value(iter, MODEL_ITEM["text_colour"], config.Prefs.views.downgradable_fg)
        installed = package.get_latest_installed()
        model.set_value(iter, MODEL_ITEM["installed"], self.mark_testing(package, installed))
        best_ebuild = package.get_best_dep_ebuild()
        latest_ebuild = package.get_latest_ebuild(include_masked = False)
        if best_ebuild:
            recommended = self.mark_testing(package, best_ebuild) #  recommended by portage
        elif latest_ebuild:
            recommended = "(" + portage_lib.get_version(latest_ebuild) + ")" # latest
        else:
            recommended = "masked" # hard masked - don't display
        model.set_value(iter, MODEL_ITEM["recommended"], recommended)
        # a very long one makes every movement in the list slow
        model.set_value(iter, MODEL_ITEM["description"], utils.shorten(package.get_properties().description, 300))
        model.set_value(iter, MODEL_ITEM["size"], package.get_size())

    def mark_testing(self, package, ebuild):
        """ Return the version, with a ~ in front if it is in testing on this architecture """
        version = portage_lib.get_version(ebuild)
        arch = portage_lib.get_arch()
        if version:
            keywords = package.get_properties(ebuild).get_keywords()
            if arch not in keywords and '~' + arch in keywords:
                return '~' + version
        return version

    def get_selected_packages(self):
        """ Return a list of all selected packages """
        model, paths = self.get_selection().get_selected_rows()
        packages = [model[path][MODEL_ITEM["package"]] for path in paths]
        return [package for package in packages if package and package.full_name != _("None")]

    def deselect_all(self, widget):
        """upgrades view deselect all packages callback"""
        debug.dprint("VIEWS: deselect_all(); right click menu call")
        model = self.get_model()
        model.foreach(self.set_select, False)

    def select_all(self, widget):
        """upgrades view deselect all packages callback"""
        debug.dprint("VIEWS: select_all(); right click menu call")
        model = self.get_model()
        model.foreach(self.set_select, True)

    def set_select(self, model, path, iter, selected):
        if model.get_value(iter,MODEL_ITEM["name"]) != _("None"):
            model.set_value(iter, MODEL_ITEM["checkbox"], selected)
            model.get_value(iter, MODEL_ITEM["package"]).is_checked = selected
        return False

    def disable_column_sort(self):
        for col in self.clickable_columns:
            col.set_clickable(False)

    def enable_column_sort(self):
        for col in self.clickable_columns:
            col.set_clickable(True)
