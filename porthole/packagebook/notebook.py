#!/usr/bin/env python3

'''
    Porthole Main Window
    The main interface the user will interact with

    Copyright (C) 2003 - 2008   Fredrik Arnerup, Brian Dolbec, 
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
'''

import gi

gi.require_version('Gtk', '3.0')
from gettext import gettext as _

from gi.repository import Gtk

from porthole.loaders.changelog import ChangelogLoader
from porthole.loaders.loaders import load_installed_files, load_textfile
from porthole.packagebook.summary import Summary
from porthole.utils import debug
from porthole.utils.dispatcher import Dispatcher
from porthole.utils.glade import load_glade
from porthole.views.depends import DependsView
from porthole.views.needed_by import NeededByView
from porthole.views.useflags import UseFlagsView


class PackageNotebook:
    """Contains all functions for managing a packages detailed views"""

    def __init__( self,  wtree, callbacks, plugin_package_tabs, parent_name = '', parent_tree = ()):
        self.package = None
        self.wtree = wtree
        self.callbacks = callbacks
        self.plugin_package_tabs = plugin_package_tabs
        self.notebook = self.wtree.get_object("notebook")
        self.installed_window = self.wtree.get_object("installed_files_scrolled_window")
        self.changelog = ChangelogLoader(self.wtree.get_object("changelog").get_buffer())
        self.installed_files = self.wtree.get_object("installed_files").get_buffer()
        self.ebuild = self.wtree.get_object("ebuild").get_buffer()
        # summary view
        scroller = self.wtree.get_object("summary_text_scrolled_window")
        self.summary = Summary(Dispatcher(self.callbacks["action_callback"]), self.callbacks["re_init_portage"])
        scroller.add(self.summary)
        self.summary.show()
        # setup the dependency treeview
        self.deps_view = DependsView(self.new_notebook, parent_name, list(parent_tree), Dispatcher(self.callbacks["action_callback"]))
        self.dep_window = {'window': None, 'notebook': None, 'callback': None, 'label': None, 'tooltip': None, 'tree': '', 'depth': 0}
        self.wtree.get_object("dependencies_scrolled_window").add(self.deps_view)
        # setup the list of packages that need this one
        self.needed_by_view = NeededByView(self.callbacks["action_callback"])
        self.wtree.get_object("needed_by_scrolled_window").add(self.needed_by_view)
        # setup the use flags tab
        self.use_flags_view = UseFlagsView(self.use_flags_changed)
        self.wtree.get_object("use_flags_box").pack_start(self.use_flags_view, True, True, 0)
        self.notebook.connect("switch-page", self.notebook_changed)
        self.reset_tabs()

    def set_package(self, package):
        """sets the package for all dispalys"""
        self.package = package
        self.reset_tabs()
        self.summary.update_package_info(package)
        self.notebook_changed(None, None, self.notebook.get_current_page())
        if self.dep_window["window"] != None and self.dep_window["notebook"] != None:
            self.dep_window["notebook"].set_new_parent(package.full_name)

    def use_flags_changed(self):
        """the use flags were saved, load everything that depends on them again"""
        if self.package:
            self.package.update_info()
            self.set_package(self.package)

    def reset_tabs(self):
        """set notebook tabs to load new package info"""
        self.loaded = {"deps": False, "changelog": False, "installed": False, "ebuild": False,
                       "needed_by": False, "use_flags": False}
        self.loaded_version= {"ebuild" : None, "installed": None, "deps": None, "use_flags": None}

    def notebook_changed(self, widget, pointer, index):
        """Catch when the user changes the notebook"""
        package = self.package
        if not package: # nothing is selected
            return
        debug.dprint("PackageNotebook notebook_changed(); self.summary.ebuild " +self.summary.ebuild +
                                    " self.loaded_version['deps'] : " + str(self.loaded_version["deps"]))
        if index == 1:
            if  self.loaded_version["deps"] != self.summary.ebuild or not self.loaded["deps"]:
                debug.dprint("PackageNotebook notebook_changed(); fill the deps view!")
                self.deps_view.fill_depends_tree(self.deps_view, package, self.summary.ebuild)
                self.loaded["deps"] = True
                self.loaded_version["deps"] = self.summary.ebuild
        elif index == 2:
            if not self.loaded["changelog"]:
                # fill in the change log
                self.changelog.load(package)
                self.loaded["changelog"] = True
        elif index == 3:
            debug.dprint("PackageNotebook notebook_changed(); load installed files for: " + str(self.summary.ebuild))
            if not self.loaded["installed"] or self.loaded_version["installed"] != self.summary.ebuild:
                # load list of installed files
                load_installed_files(self.installed_window, self.installed_files, package, self.summary.ebuild )
                self.loaded["installed"] = True
                self.loaded_version["installed"] = self.summary.ebuild
        elif index == 4:
            debug.dprint("PackageNotebook notebook_changed(); self.summary.ebuild = " + str(self.summary.ebuild))
            if not self.loaded["ebuild"] or self.loaded_version["ebuild"] != self.summary.ebuild:
                load_textfile(self.ebuild, package, "version_ebuild", self.summary.ebuild)
                self.loaded["ebuild"] = True
                self.loaded_version["ebuild"] = self.summary.ebuild
        elif index == 5:
            if not self.loaded["needed_by"]:
                self.needed_by_view.fill(package)
                self.loaded["needed_by"] = True
        elif index == 6:
            if not self.loaded["use_flags"] or self.loaded_version["use_flags"] != self.summary.ebuild:
                self.use_flags_view.fill(package, self.summary.ebuild)
                self.loaded["use_flags"] = True
                self.loaded_version["use_flags"] = self.summary.ebuild
        else:
            for i in self.plugin_package_tabs:
                #Search through the plugins dictionary and select the correct one.
                if self.plugin_package_tabs[i][2] == index:
                    self.plugin_package_tabs[i][0]( package )

    def clear_notebook(self):
        """ Clear all notebook tabs & disable them """
        debug.dprint("PackageNotebook clear_notebook()")
        self.package = None
        self.summary.update_package_info(None)
        self.deps_view.clear()
        self.changelog.clear()
        self.needed_by_view.clear()
        self.use_flags_view.clear()
        self.installed_files.set_text('')
        self.ebuild.set_text('')

    def new_notebook(self, callback, parent_name, parent_tree): #, package):
        """creates a new popup window containing a new notebook instance
        to display 'package'"""
        self.dep_window["callback"] = callback
        self.dep_window["tree"] = parent_tree
        self.dep_window['name'] = parent_name
        if not self.dep_window["window"]:
            self.dep_window['window'] = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
            #self.dep_window['depth'] += 1 # increase the depth number since it is a new window
            v_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            h_box = Gtk.Box()
            label1 = Gtk.Label(label=_("Viewing Dependency of: "))
            h_box.pack_start(label1, False, False, 0)
            self.dep_window['label'] = Gtk.Label()
            h_box.pack_start(self.dep_window['label'], False, False, 0)
            label2 = Gtk.Label(label='')
            h_box.pack_start(label2, True, True, 0)
            v_box.pack_start(h_box, False, False,3)
            self.dep_window['label'].set_has_tooltip(True)
            self.dep_window['label'].set_tooltip_text('')
            self.deptree = load_glade("porthole.glade", "notebook")
            self.dep_window["notebook"] = PackageNotebook(self.deptree, self.callbacks, self.plugin_package_tabs, parent_name, parent_tree[:])
            v_box.pack_start(self.dep_window["notebook"].notebook, True, True, 0)
            self.dep_window["window"].add(v_box)
            self.dep_window["window"].connect("destroy", self.close_window)
            self.dep_window["window"].resize(600, 400)
            self.dep_window["window"].show_all()
            debug.dprint("PackageNotebook: new_notebook(); created a new dep_window")
        return self.dep_window

    def close_window(self, *widget):
        # first check for and close any children
        if self.dep_window["window"] != None and self.dep_window["notebook"] != None:
            self.dep_window["notebook"].close_window()
        if self.dep_window["window"]:
            self.dep_window["window"].destroy()
            del self.dep_window["window"], self.dep_window["notebook"]
            self.dep_window["window"] = None
            self.dep_window["notebook"] = None
            # tell the initiator that it is destroyed
            if self.dep_window["callback"]:
                self.dep_window["callback"]()
                self.dep_window["callback"] = None
            self.dep_window['tree'] = None

    def set_new_parent(self, name):
        """the package of the parent notebook changed, the dependency that is
        shown here no longer belongs to it"""
        debug.dprint("PackageNotebook set_new_parent(); " + name)
        self.notebook.set_sensitive(False)
        if self.dep_window["notebook"] != None:
            self.dep_window["notebook"].set_new_parent(name)
