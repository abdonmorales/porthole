#!/usr/bin/env python3

'''
    Porthole Plugin Interface
    Imports and interacts with plugins

    Copyright (C) 2003 - 2008 Brian Bockelman, Brian Dolbec, Tommy Iorns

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
import importlib
import os
from gettext import gettext as _

from gi.repository import Gtk

from porthole import config
from porthole.utils import debug
from porthole.utils.glade import load_glade


class PluginManager:
    """Handles all of our plugins"""
    def __init__(self, porthole_instance):
        #Scan through the contents of the directories
        #Load any plugins it sees
        #self.path_list = path_list
        plugin_dir = config.Prefs.PLUGIN_DIR
        self.porthole_instance = porthole_instance
        self.plugins = []
        for entry in sorted(os.listdir(plugin_dir)):
            if os.access(os.path.join(plugin_dir, entry, '__init__.py'), os.R_OK):
                debug.dprint("PLUGIN: PluginManager.init(); valid plugin found: %s" % entry)
                plugin = Plugin(entry, plugin_dir, self)
                if plugin.valid:
                    self.plugins.append(plugin)
        self.event_all("load", self)

    def event_all(self, event, *args):
        for i in self.plugins:
            i.event(event, *args)
            #We should really check our prefs here to see if they should automatically be enabled.
            i.enabled = i.is_installed and i.name in config.Prefs.plugins.active_list
            if i.enabled:
                i.event("enable")

    def plugin_list(self):
        return self.plugins

    def new_menuitem(self, label):
        menuitem = self.porthole_instance.new_plugin_menuitem(label)
        return menuitem

    def del_menuitem(self, menuitem):
        self.porthole_instance.del_plugin_menuitem(menuitem)

    def new_package_tab(self, *args):
        #I separate the main window from the plugins in case if we ever
        #want to execute the plugins in a separate thread
        return self.porthole_instance.new_plugin_package_tab(*args)

    def del_package_tab(self, *args):
        return self.porthole_instance.del_plugin_package_tab(*args)

    def run_command(self, name, command):
        """run a command in the terminal window, or put it in the queue"""
        self.porthole_instance.process_manager.add(name, command, None, _("Porthole Main Window"))

    def destroy(self):
        for i in self.plugins:
            i.event("unload")

    def get_plugin(self, plugin_name):
        for i in self.plugins:
            if i.name == plugin_name:
                return i
        return None

class Plugin:
    """Class that defines all of our plugins"""
    def __init__(self, name, path, manager):
        debug.dprint("PLUGIN: init(); New plugin being made: '%(name)s' in %(path)s" % locals())
        self.name = name
        self.path = path
        self.event_table = {}
        self.desc = ''
        self.manager = manager
        self.enabled = False
        self.is_installed = False
        self.valid = self.initialize_plugin()

    def initialize_plugin(self):
        """import the plugin, returns False if that failed"""
        try:
            self.module = importlib.import_module('porthole.plugins.' + self.name)
            self.event_table = self.module.event_table
            self.desc = self.module.desc
            self.is_installed = self.module.is_installed
        except Exception as e:  # an error in a plugin must not stop porthole
            debug.dprint("PLUGIN: initialize_plugin(); Error loading plugin '%s' in %s: %s: %s"
                         % (self.name, self.path, type(e).__name__, e))
            return False
        debug.dprint("PLUGIN: %s is_installed = %s, event_table = %s"
                     % (self.name, self.is_installed, self.event_table))
        return True

    def toggle_enabled(self):
        if self.enabled == True:
            self.enabled = False
            self.event("disable")
        else:
            self.enabled = True
            self.event("enable")

    def event(self, event, *args):
        debug.dprint("PLUGIN: Event: " + event + ", Plugin: " + self.name)
        if event not in self.event_table:
            debug.dprint("PLUGIN: event(): %s , not defined for plugin: %s" %(event,self.name))
            return None
        return self.event_table[event](*args)

class PluginGUI:
    """Class to implement plugin architecture."""

    def __init__(self, plugin_manager):
        """ Initialize Plugins Dialog Window """
        # Preserve passed parameters and manager
        self.plugin_manager = plugin_manager
        self.wtree = load_glade("porthole.glade", "plugin_dialog")

        # Connect Callbacks
        callbacks = {
            "on_okbutton_clicked": self.destroy_cb,
            "on_plugin_dialog_destroy": self.destroy_cb
        }
        self.wtree.connect_signals(callbacks)
        self.create_plugin_list()

    def create_plugin_list(self):
        """Creates the list-view of the plugins"""
        self.plugin_view = self.wtree.get_object("plugin_view")

        self.liststore = Gtk.ListStore(bool, str, bool)
        self.plugin_view.set_model(self.liststore)
        for i in self.plugin_manager.plugin_list():
            self.liststore.append([bool(i.enabled), i.name, bool(i.is_installed)])
        cb_column = Gtk.TreeViewColumn(_("Enable"))
        text_column = Gtk.TreeViewColumn(_("Plug-in"))
        installed_column = Gtk.TreeViewColumn(_("Installed"))

        cell_tg = Gtk.CellRendererToggle()
        cell_tx = Gtk.CellRendererText()
        cell_in = Gtk.CellRendererText()
        cb_column.pack_start(cell_tg, True)
        text_column.pack_start(cell_tx, True)
        installed_column.pack_start(cell_in, True)

        self.plugin_view.append_column(cb_column)
        self.plugin_view.append_column(text_column)
        self.plugin_view.append_column(installed_column)

        cb_column.add_attribute(cell_tg,"active",0)
        text_column.add_attribute(cell_tx,"text",1)
        installed_column.add_attribute(cell_in,"text",2)

        cell_tg.connect("toggled", self.cb_toggled)
        selection = self.plugin_view.get_selection()
        selection.set_mode(Gtk.SelectionMode.SINGLE)
        selection.connect("changed", self.sel_changed)
        first = self.liststore.get_iter_first()
        if first:
            selection.select_iter(first)

    #Callbacks:
    def cb_toggled( self, widget, path ):
        """Handles the enabled/disabled checkbox"""
        row = self.liststore.get_iter(path)
        changed_plugin = self.plugin_manager.get_plugin(self.liststore.get_value(row, 1))
        if not changed_plugin.is_installed:
            return
        changed_plugin.toggle_enabled()
        self.liststore.set_value(row, 0, changed_plugin.enabled)
        active_list = [name for name in config.Prefs.plugins.active_list if name != changed_plugin.name]
        if changed_plugin.enabled:
            active_list.append(changed_plugin.name)
        config.Prefs.plugins.active_list = active_list

    def sel_changed(self, selection, *args):
        treemodel, row = selection.get_selected()
        if not row:
            return
        changed_plugin = self.plugin_manager.get_plugin(treemodel.get_value(row, 1))
        self.wtree.get_object("plugin_desc").get_buffer().set_text(changed_plugin.desc)
        #Load a plugin's option screen here

    def destroy_cb(self, *args):
        window = self.wtree.get_object("plugin_dialog")
        if window:
            window.destroy()
