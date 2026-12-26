#!/usr/bin/env python3

'''
    Porthole Main Window
    The main interface the user will interact with

    Copyright (C) 2003 - 2008
    Fredrik Arnerup, Brian Dolbec, 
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

import os
from gettext import gettext as _

import gi

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GLib, Gtk

from porthole import backends, config, db
from porthole.advancedemerge.advemerge import AdvancedEmergeDialog
from porthole.backends.utilities import get_sync_info
from porthole.db.masked import KEYWORD, MASK, NO_KEYWORD, find_change
from porthole.db.user_configs import CONFIG_FILES, CONFIG_TYPES
from porthole.dialogs.about import AboutDialog
from porthole.dialogs.command import RunDialog
from porthole.dialogs.comment import ask_comment
from porthole.dialogs.configure import ConfigDialog
from porthole.dialogs.simple import SingleButtonDialog, YesNoDialog, message_dialog
from porthole.loaders.loaders import load_help_page
from porthole.packagebook.notebook import PackageNotebook
from porthole.plugin import PluginGUI, PluginManager
from porthole.readers.deprecated import DeprecatedReader
from porthole.readers.search import SearchReader
from porthole.readers.sets import SetListReader
from porthole.readers.upgradeables import UpgradableListReader
from porthole.terminal.saved_queue import SavedQueue
from porthole.terminal.terminal import ProcessManager
from porthole.utils import debug, utils
from porthole.utils.dispatcher import Dispatcher
from porthole.utils.glade import load_glade
from porthole.views.category import CategoryView
from porthole.views.models import MODEL_ITEM as PACKAGE_MODEL_ITEM
from porthole.views.package import DEPRECATED, PACKAGES, SEARCH, SETS, UPGRADABLE, PackageView

portage_lib = backends.portage_lib

SHOW_ALL = 0
SHOW_INSTALLED = 1
SHOW_SEARCH = 2
SHOW_UPGRADE = 3
SHOW_DEPRECATED = 4
SHOW_SETS = 5
INDEX_TYPES = ["All", "Installed", "Search", "Upgradable", "Deprecated", "Sets"]
GROUP_SELECTABLE = [SHOW_UPGRADE, SHOW_DEPRECATED , SHOW_SETS]
ON = True
OFF = False
# why an ebuild is masked
MASK_REASONS = {KEYWORD: _("It is still in testing (~%s)."),
                NO_KEYWORD: _("It has no keyword for %s, so nobody has tested it there."),
                MASK: _("It is in package.mask:")}
# create the translated reader type names
READER_NAMES = {"Deprecated": _("Deprecated"), "Sets": _("Sets"), "Upgradable": _("Upgradable")}

# menu check items that set an option in config.Prefs.emerge
EMERGE_SETTINGS = ["pretend", "fetch", "update", "verbose", "noreplace", "oneshot"]

class MainWindow:
    """Main Window class to setup and manage main window interface."""
    def __init__(self):
        debug.dprint("MAINWINDOW: process id = %d ****************" %os.getpid())
        # setup prefs
        config.Prefs.myarch = portage_lib.get_arch()
        debug.dprint("MAINWINDOW: Prefs.myarch = " + config.Prefs.myarch)
        # set if we are root or not
        self.is_root = utils.is_root()
        debug.dprint("MAINWINDOW: __init__(); is_root = " + str(self.is_root))
        # setup glade
        self.wtree = load_glade("porthole.glade", "main_window")
        # register callbacks
        callbacks = {
            "on_main_window_destroy" : self.goodbye,
            "on_quit1_activate" : self.quit,
            "on_emerge_package" : self.emerge_btn,
            "on_adv_emerge_package" : self.adv_emerge_btn,
            "on_unmerge_package" : self.unmerge_btn,
            "on_sync_tree" : self.sync_tree,
            "on_upgrade_packages" : self.upgrade_packages,
            "on_package_search" : self.package_search,
            "on_search_entry_activate": self.package_search,
            "on_search_entry_icon": self.show_search_menu,
            "on_help_contents" : self.help_contents,
            "on_about" : self.about,
            "view_filter_changed" : self.view_filter_changed,
            "on_search_descriptions1_activate" : self.search_set,
            "on_open_log" : self.open_log,
            "on_run_custom" : self.custom_run,
            "on_reload_db" : self.reload_db,
            "on_re_init_portage" : self.re_init_portage,
            "on_cancel_btn" : self.on_cancel_btn,
            "on_plugin_settings_activate" : self.plugin_settings_activate,
            "on_view_refresh" : self.reload_view,
            "on_root_warning_clicked" : self.check_for_root,
            "on_configure_porthole" : self.configure_porthole,
            "on_queue_button" : self.show_queue_menu,
        }
        self.wtree.connect_signals(callbacks)
        self.set_statusbar2("Starting")
        # aliases for convenience
        self.mainwindow = self.wtree.get_object("main_window")
        # save the mainwindow widget to Config for use by other modules as a parent window
        config.Mainwindow = self.mainwindow
        callbacks = {
            "action_callback" : self.action_callback,
            "re_init_portage" : self.re_init_portage,
            "set_package_actions_sensitive" : self.set_package_actions_sensitive
        }
        # initialize this now cause we need it next
        self.plugin_package_tabs = {}
        # create the primary package notebook
        self.packagebook = PackageNotebook(self.wtree, callbacks, self.plugin_package_tabs)
        # setup the category view
        self.category_view = CategoryView()
        self.category_view.register_callback(self.category_changed)
        self.wtree.get_object("category_scrolled_window").add(self.category_view)
        # setup the package treeview
        self.package_view = PackageView()
        self.package_view.register_callbacks(self.action_callback)
        self.wtree.get_object("package_scrolled_window").add(self.package_view)
        # how should we setup our saved menus?
        self.set_emerge_menu()
        for option in EMERGE_SETTINGS:
            self.wtree.get_object(option).connect("activate", self.emerge_setting_set, option)
        self.wtree.get_object("search_descriptions1").set_active(bool(config.Prefs.main.search_desc))
        # setup a convienience tuple
        self.tool_widgets = ["emerge_package1","adv_emerge_package1","unmerge_package1","btn_emerge",
                     "btn_adv_emerge","btn_unmerge", "btn_sync", "view_refresh", "view_filter"]
        self.widget = {}
        for x in self.tool_widgets:
            self.widget[x] = self.wtree.get_object(x)
            if not self.widget[x]:
                debug.dprint("MAINWINDOW: __init__(); Failure to obtain widget '%s'" %x)
        self.sync_tip = _(" Synchronise Package Database \n The last sync was done:\n")
        # set the sync label to the saved one set in the options
        self.widget["btn_sync"].set_label(config.Prefs.globals.Sync_label)
        self.widget["view_refresh"].set_sensitive(False)
        # restore last window width/height
        if config.Prefs.main.xpos and config.Prefs.main.ypos:
            self.mainwindow.move(config.Prefs.main.xpos, config.Prefs.main.ypos)
        self.mainwindow.resize(config.Prefs.main.width, config.Prefs.main.height)
        # connect gtk callback for window movement and resize events
        self.mainwindow.connect("configure-event", self.size_update)
        # restore maximized state and set window-state-event handler to keep track of it
        if config.Prefs.main.maximized:
            self.mainwindow.maximize()
        self.mainwindow.connect("window-state-event", self.on_window_state_event)
        # move horizontal and vertical panes
        self.hpane = self.wtree.get_object("hpane")
        self.hpane.set_position(config.Prefs.main.hpane)
        self.hpane.connect("notify", self.on_pane_notify)
        self.vpane = self.wtree.get_object("vpane")
        self.vpane.set_position(config.Prefs.main.vpane)
        self.vpane.connect("notify", self.on_pane_notify)
        # Intercept the window delete event signal
        self.mainwindow.connect('delete-event', self.confirm_delete)
        # initialize now so that the update_db_callback doesn't puke
        self.plugin_manager = None
        # initialize our data
        self.init_data()
        if config.Prefs.main.show_nag_dialog:
            # let the user know if he can emerge or not
            self.check_for_root()
        self.toolbar_expander = self.wtree.get_object("toolbar_expander")
        # This should be set in the glade file, but doesn't seem to work ?
        self.toolbar_expander.set_expand(True)
        # create and start our process manager
        self.process_manager = ProcessManager(utils.environment(), False)
        self.process_manager.queue_changed = self.queue_changed
        # what was left in the queue the last time
        self.saved_queue = SavedQueue(config.Prefs.QUEUE_FILE)
        # populate the view_filter menu
        self.widget["view_filter_list"] = Gtk.ListStore(str)
        for i in [_("All Packages"), _("Installed Packages"), _("Search Results"), _("Upgradable Packages"),
                    _("Deprecated Packages"), _("Sets")]:
            self.widget["view_filter_list"].append([i])
        self.widget["view_filter"].set_model(self.widget["view_filter_list"])
        self.widget["view_filter"].set_active(SHOW_ALL)
        self.setup_plugins()
        debug.dprint("MAINWINDOW: Showing main window")
        self.mainwindow.show_all()
        # hide plugin menu if no plugins are active (show_all overrides prior hide)
        if not self.needs_plugin_menu:
            self.plugin_root_menu.hide()
        if self.is_root or utils.can_gksu():
            # hide warning toolbar widget if we have root or can escalate
            debug.dprint("MAINWINDOW: __init__(); hiding btn_root_warning")
            self.wtree.get_object("btn_root_warning").hide()
        GLib.idle_add(self.restore_queue)

    def setup_plugins(self):
        #Plugin-related statements
        self.needs_plugin_menu = False
        debug.dprint("MAIN: setup_plugins: plugin path: %s" % config.Prefs.PLUGIN_DIR)
        self.plugin_root_menu = Gtk.MenuItem(label=_("Active Plugins"))
        self.plugin_menu = Gtk.Menu()
        self.plugin_root_menu.set_submenu(self.plugin_menu)
        self.wtree.get_object("menubar").append(self.plugin_root_menu)
        self.plugin_manager = PluginManager(self)

    def init_data(self):
        # set things we can't do unless a package is selected to not sensitive
        self.set_package_actions_sensitive(False)
        debug.dprint("MAINWINDOW: init_data(); Initializing data")
        # set status
        self.status_root = _("Loading database")
        self.set_statusbar2(_("Initializing database. Please wait..."))
        self.progressbar = self.wtree.get_object("progressbar1")
        self.set_cancel_btn(OFF)
        db.db.set_callback(self.update_db_read)
        portage_lib.settings.set_ready_callback(Dispatcher(self.packages_ready))
        # init some dictionaries
        self.current_cat_name = {}
        self.current_cat_cursor = {}
        self.current_pkg_name = {}
        self.current_pkg_cursor = {}
        self.current_pkg_path = {}
        self.pkg_list = {}
        self.pkg_count = {}
        self.loaded = {}
        for i in ["All", "Installed", "Upgradable", "Deprecated", "Search", "Sets"]:
            self.current_cat_name[i] = None
            self.current_cat_cursor[i] = None
            self.current_pkg_name[i] = None
            self.current_pkg_cursor[i] = None
            self.current_pkg_path[i] = None
            if i not  in ["All", "Installed"]:
                # init pkg lists, counts
                self.pkg_list[i] =  {}
                self.pkg_count[i] =  {}
                self.loaded[i] = False

        # next add any index names that need to be reset on a reload
        self.loaded_resets = ["Search", "Deprecated"]
        self.current_search = None
        self.desc_dialog = None
        db.db.set_desc_callback(self.desc_thread_update)
        # view filter setting
        self.last_view_setting = None
        # set notebook tabs to load new package info
        self.packagebook.reset_tabs()
        self.reader_running = False
        self.search_thread = None
        self.reader = None
        self.reload = False
        self.upgrade_view = False
        self.get_sync_time()
        self.set_sync_tip()
        self.new_sync = False

    def reload_db(self, *widget):
        debug.dprint("MAINWINDOW: reload_db() callback")
        self.progress_done(True)
        for x in self.loaded_resets:
            self.loaded[x] = False
        for i in ["All", "Installed"]:
            self.current_pkg_path[i] = None
        self.current_pkg_cursor["Search"] = None
        portage_lib.settings.reload_world()
        self.upgrade_view = False
        self.get_sync_time()
        self.set_sync_tip()
        # load the db
        db.db.db_init(self.new_sync)
        self.reload = True
        self.new_sync = False
        # set status
        self.status_root = _("Reloading database")
        self.set_statusbar2(self.status_root)
        return False

    def reload_view(self, *widget):
        """reload the package view"""
        if self.widget["view_filter"].get_active() == SHOW_UPGRADE:
            self.loaded["Upgradable"] = False
        else:
            self.category_view.populate(list(db.db.categories.keys()))
        self.package_view.clear()
        self.set_package_actions_sensitive(False, None)
        # update the views by calling view_filter_changed
        self.view_filter_changed(self.widget["view_filter"])
        return False

    def sync_callback(self):
        """re-initializes portage so it uses the new metadata cache
           then init our db"""
        try:
            portage_lib.settings.reset()
        except portage_lib.RepositoryError as e:
            debug.dprint("MAINWINDOW: sync_callback(); %s" % e)
            message_dialog(self.mainwindow, Gtk.MessageType.ERROR, Gtk.ButtonsType.CLOSE, str(e))
            return
        self.new_sync = True
        self.reload_db()
        self.refresh()

    def get_sync_time(self):
        """gets and returns the timestamp info saved during
           the last portage tree sync"""
        self.last_sync, self.valid_sync = get_sync_info()

    def set_sync_tip(self):
        """Sets the sync tip"""
        self.widget["btn_sync"].set_tooltip_text(self.sync_tip + ' ' + self.last_sync + ' ')

    def action_callback(self, action = None, arg = None):
        debug.dprint("MAINWINDOW: action_callback(); caller = %s, action = '%s', arg = %s" %(arg['caller'], str(action), str(arg)))
        if action == "show package":
            self.show_package(arg['full_name'])
            return True
        elif "adv_emerge" in action:
            if 'package' in arg:
                package = arg['package']
            elif 'full_name' in arg:
                package = db.db.get_package(arg['full_name'])
            else:
                debug.dprint("MAINWINDOW: action_callback(); did not get an expected arg variable for 'adv_emerge' action arg = " + str(arg))
                return False
            self.adv_emerge_package(package)
            return True
        elif "package changed" in action:
            self.package_changed(arg['package'])
            return True
        elif "refresh" in action:
            self.refresh()
            return True
        elif "emerge" in action:
            command = config.Prefs.commands.emerge
        elif "unmerge" in action:
            command = config.Prefs.commands.unmerge
        else:
            debug.dprint("MAINWINDOW: action_callback(): unknown action '%s'" % str(action))
            return False
        if arg.get('packages'):
            old_pretend_value = config.Prefs.emerge.pretend
            config.Prefs.emerge.pretend = "pretend" in action
            try:
                if "emerge" in action:
                    self.emerge_packages(arg['packages'], "sudo" in action)
                else:
                    self.unmerge_packages(arg['packages'], "sudo" in action)
            finally:
                config.Prefs.emerge.pretend = old_pretend_value
            return True
        if "sudo" in action:
            command = utils.root_prefix() + command
        if "ebuild" in arg:
            full_name = portage_lib.get_full_name(arg['ebuild'])
            atom = '=' + arg['ebuild']
        elif arg.get('package'):
            atom = full_name = arg['package'].full_name
        elif arg.get('full_name'):
            atom = full_name = arg['full_name']
        else:
            debug.dprint("MAINWINDOW action_callback(): unknown arg '%s'" % str(arg))
            return False
        # the action says if it is a pretend, not the setting
        old_pretend_value = config.Prefs.emerge.pretend
        config.Prefs.emerge.pretend = "pretend" in action
        try:
            options = config.Prefs.emerge.get_string()
            if "emerge" in action and "ebuild" not in arg:
                options = self.emerge_options(db.db.get_package(full_name))
            command += options + atom
        finally:
            config.Prefs.emerge.pretend = old_pretend_value
        def run():
            self.setup_command(portage_lib.get_name(full_name), command)
        if "emerge" in action and "pretend" not in action:
            self.accept_masked([(db.db.get_package(full_name), arg.get('ebuild'))], run)
        else:
            run()
        return True

    def check_for_root(self, *args):
        """figure out if the user can emerge or not..."""
        if not self.is_root and not utils.can_gksu():
            self.no_root_dialog = SingleButtonDialog(_("No root privileges"),
                            self.mainwindow,
                            _("No privilege escalation tool found.\n"
                            "Please install doas, sudo, or pkexec to use\n"
                            "all features of Porthole."),
                            self.remove_nag_dialog,
                            _("_Ok"))

    def remove_nag_dialog(self, widget, response):
        """ Remove the nag dialog and set it to not display next time """
        self.no_root_dialog.destroy()
        config.Prefs.main.show_nag_dialog = False

    def set_statusbar2(self, to_string):
        """Update the statusbar without having to use push and pop."""
        statusbar2 = self.wtree.get_object("statusbar2")
        statusbar2.pop(0)
        statusbar2.push(0, to_string)

    def update_db_read(self, args): # extra args for dispatcher callback
        """Update the statusbar according to the number of packages read."""
        #args ["nodecount", "allnodes_length","done"]
        if args["done"] == False:
            count = args["nodecount"]
            if count > 0:
                self.set_statusbar2(_("%(base)s: %(count)i packages read")
                                     % {'base':self.status_root, 'count':count})
            if args["allnodes_length"]:
                fraction = min(1.0, count / args["allnodes_length"])
                self.progressbar.set_text(str(int(fraction * 100)) + "%")
                self.progressbar.set_fraction(fraction)
        elif args['db_thread_error']:
            # todo: display error dialog instead
            self.progress_done(False)
            self.set_statusbar2(str(args['db_thread_error']))
            self.reload = False
            # these are needed to try it again or to quit
            for x in ["menubar", "toolbar"]:
                self.wtree.get_object(x).set_sensitive(True)
        else: # args["done"] == True - db_thread is done
            self.progressbar.set_text("100%")
            self.progressbar.set_fraction(1.0)
            self.set_statusbar2(_("%(base)s: Populating tree") % {'base':self.status_root})
            self.update_statusbar(SHOW_ALL)
            debug.dprint("MAINWINDOW: setting menubar,toolbar,etc to sensitive...")
            for x in ["menubar","toolbar","view_filter","search_entry","btn_search","view_refresh"]:
                self.wtree.get_object(x).set_sensitive(True)
            if self.plugin_manager and not self.plugin_manager.plugins: # no plugins
                self.wtree.get_object("plugin_settings").set_sensitive(False)
            # make sure we search again if we reloaded!
            mode = self.widget["view_filter"].get_active()
            debug.dprint("MAINWINDOW: update_db_read() mode = " + str(mode) + ' type = ' + str(type(mode)))
            if  mode in [SHOW_SEARCH]:
                # update the views by calling view_filter_changed
                self.view_filter_changed(self.widget["view_filter"])
                # reset the upgrades list if it is loaded and not being viewed
                self.loaded["Upgradable"] = False
                if self.reload:
                    # reset _last_selected so it thinks this package is new again
                    self.package_view._last_selected = None
                    if self.current_pkg_cursor["Search"] != None \
                            and self.current_pkg_cursor["Search"][0]: # should fix a type error in set_cursor; from pycrash report
                        # re-select the package
                        self.package_view.set_cursor(self.current_pkg_cursor["Search"][0],
                                                     self.current_pkg_cursor["Search"][1])
            elif self.reload and mode in [SHOW_ALL, SHOW_INSTALLED]:
                # reset last_category and _last_selected so it thinks that they are new again
                self.category_view.last_category = None
                self.package_view._last_selected = None
                # this re-selects the category and the package
                self.view_filter_changed(self.widget["view_filter"])
                # reset the upgrades list if it is loaded and not being viewed
                self.loaded["Upgradable"] = False
            else:
                if self.reload:
                    self.widget['view_refresh'].set_sensitive(True)
                else:
                    debug.dprint("MAINWINDOW: db_thread is done, reload_view()")
                    # need to wait until all other events are done for it to show when the window first opens
                    GLib.idle_add(self.reload_view)
            debug.dprint("MAINWINDOW: Made it thru a reload, returning...")
            self.progress_done(False)
            self.reload = False

    def setup_command(self, package_name, command, run_anyway=False, sender=None):
        """Setup the command to run or not"""
        # these can be run by any user and don't change anything
        read_only = utils.pretend_check(command) or utils.help_check(command) or utils.info_check(command)
        has_prefix = utils.split_root_prefix(command)[0] != ''
        debug.dprint("MAINWINDOW: setup_command(); read_only = %s, has_prefix = %s" % (read_only, has_prefix))
        if not (self.is_root or run_anyway or has_prefix or read_only):
            debug.dprint("MAINWINDOW: Must be root user to run command '%s' " % command)
            self.check_for_root() # displays not root dialog
            return False
        if read_only:
            callback = lambda: None  # a function that does nothing
        elif package_name == "Sync Portage Tree":
            callback = self.sync_callback
        else:
            callback = self.reload_db
        self.process_manager.add(package_name, command, callback, sender or _("Porthole Main Window"))
        return True

    def show_queue_menu(self, button):
        """callback for the queue toolbutton, shows a menu to control the terminal queue"""
        queue = self.process_manager.get_queue()
        menu = Gtk.Menu()
        for label, callback, sensitive in [
            (_("_Start the queue"), self.start_queue, queue.queue_paused),
            (_("_Pause the queue"), queue.pause, not queue.queue_paused),
            (_("Set the _timer..."), lambda widget: queue.timer(parent=self.mainwindow), True),
            (None, None, False),
            (_("Show the _queue"), lambda widget: self.process_manager.show_queue(), True),
        ]:
            if label is None:
                item = Gtk.SeparatorMenuItem()
            else:
                item = Gtk.MenuItem(label=label, use_underline=True, sensitive=sensitive)
                item.connect("activate", callback)
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(button)
        menu.popup_at_widget(button, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
        self.queue_menu = menu

    def start_queue(self, widget):
        """continue with the commands in the queue"""
        queue = self.process_manager.get_queue()
        if queue.pending_commands():
            self.process_manager.window.present()
        queue.restart()

    def queue_changed(self):
        """the terminal queue or its status has changed"""
        button = self.wtree.get_object("btn_queue")
        queue = self.process_manager.process_queue
        button.set_stock_id("gtk-media-pause" if queue.queue_paused else "gtk-media-play")
        button.set_tooltip_text(self.process_manager.queue_status())
        self.saved_queue.save(queue.pending_commands())

    def restore_queue(self):
        """offer to put the commands back in the queue that were left in it when porthole ended"""
        commands = self.saved_queue.load()
        if not commands:
            return False
        # a command can have hundreds of packages, the dialog has to fit on the screen
        lines = [utils.shorten(command["command"], 150) for command in commands[:10]]
        if len(commands) > len(lines):
            lines.append("...")
        result = message_dialog(self.mainwindow, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO,
                                _("These commands were left in the queue when Porthole was closed:\n\n%s\n\n"
                                  "Do you want to put them back in the queue? "
                                  "It will be paused until you start it.") % "\n".join(lines))
        if result != Gtk.ResponseType.YES:
            self.saved_queue.save([])
            return False
        self.process_manager.get_queue().pause()
        for command in commands:
            self.setup_command(command["name"], command["command"], run_anyway=True, sender=command["sender"])
        self.process_manager.show_queue()
        return False

    def show_package(self, full_name):
        """select an installed package in the views"""
        if self.widget["view_filter"].get_active() not in [SHOW_ALL, SHOW_INSTALLED]:
            self.widget["view_filter"].set_active(SHOW_INSTALLED)
        category, name = full_name.split("/")
        self.select_category_package(category, name, self.widget["view_filter"].get_active())

    def add_root_prefix(self, command, sudo=False):
        """return the command with the prefix to run it as root if it is needed"""
        if (sudo or not self.is_root) and not config.Prefs.emerge.pretend:
            return utils.root_prefix() + command
        return command

    def set_emerge_menu(self):
        """set the check items in the menu to the emerge options in the preferences"""
        for option in EMERGE_SETTINGS:
            self.wtree.get_object(option).set_active(bool(getattr(config.Prefs.emerge, option)))

    def emerge_setting_set(self, widget, option='null'):
        """Set whether or not we are going to use an emerge option"""
        debug.dprint("MAINWINDOW: emerge_setting_set(%s)" %option)
        debug.dprint("MAINWINDOW: emerge_setting_set; " + str(widget) + " " + option)
        setattr(config.Prefs.emerge, option, widget.get_active())

    def search_set(self, widget):
        """Set whether or not to search descriptions"""
        config.Prefs.main.search_desc = widget.get_active()

    def emerge_btn(self, widget, sudo=False):
        """callback for the emerge toolbutton and menu entries"""
        self.emerge_packages(self.package_view.get_selected_packages(), sudo)

    def emerge_options(self, *packages):
        """return the string with the emerge options for the packages"""
        options = config.Prefs.emerge.get_string()
        if (config.Prefs.emerge.noreplace and not config.Prefs.emerge.update
                and any(package and package.is_upgradable() for package in packages)):
            # --noreplace alone skips a package if any version of it is installed
            options += config.Prefs.commands.options("update")[1:]
        if len(packages) > 1:
            # the others do not have to wait until an error is solved
            options += config.Prefs.commands.options("keep_going")[1:]
        return options

    def emerge_packages(self, packages, sudo=False):
        """Emerge the packages with one command."""
        if not packages:
            return
        command = (config.Prefs.commands.emerge + self.emerge_options(*packages)
                   + " ".join(package.full_name for package in packages))
        command = self.add_root_prefix(command, sudo)
        def run():
            self.setup_command(self.command_name(packages), command)
        if config.Prefs.emerge.pretend:
            run()
        else:
            self.accept_masked([(package, None) for package in packages], run)

    def command_name(self, packages):
        """return the name to show in the queue for a command with these packages"""
        return ", ".join(package.get_name() for package in packages)

    def accept_masked(self, items, callback):
        """offer to unmask the masked ones of the (package, ebuild) items, ebuild can
        be None. Calls callback when they are not masked, or if porthole can't do that"""
        if not (self.is_root or utils.can_gksu()):
            callback()
            return
        configs = []
        changed = []
        for package, ebuild in items:
            change = find_change(package, ebuild) if package else None
            if not change:
                continue
            reasons = [MASK_REASONS[reason] % portage_lib.get_arch() if "%s" in MASK_REASONS[reason]
                       else MASK_REASONS[reason] for reason in change.reasons]
            if MASK in change.reasons:
                reasons.append(portage_lib.get_masking_reason(change.ebuild))
            message = _("%s is masked:") % change.ebuild + "\n\n" + "\n".join(reasons) + "\n\n"
            message += _("Do you want to add this to your configuration and emerge it?") + "\n"
            for mytype, args in change.configs:
                message += "\n" + CONFIG_FILES[CONFIG_TYPES.index(mytype)] + ":  " + " ".join(
                    ([args.get("name") or args.get("ebuild")] if len(args) > 1 else []) + args["add"])
            comment = ask_comment(self.mainwindow, message, _("_Accept and emerge"))
            if comment is None:
                return
            configs += [(mytype, dict(args, comment=comment)) for mytype, args in change.configs]
            changed.append((package, change.ebuild))

        def next_change():
            if configs:
                # portage has to know about the last change before the next one
                mytype, args = configs.pop(0)
                db.userconfigs.set_user_config(mytype, callback=next_change, **args)
                return
            for package, ebuild in changed:
                package.update_info()
                if portage_lib.get_masking_status(ebuild):
                    message_dialog(self.mainwindow, Gtk.MessageType.ERROR, Gtk.ButtonsType.OK,
                                   _("%s is still masked, the configuration was not changed.") % ebuild)
                    return
            if changed:
                self.refresh()
            callback()
        next_change()

    def adv_emerge_btn(self, widget):
        """Advanced emerge of the currently selected package."""
        package = utils.get_treeview_selection(self.package_view, 2)
        if package:
            self.adv_emerge_package(package)

    def adv_emerge_package(self, package):
        """Advanced emerge of the package."""
        # Activate the advanced emerge dialog window
        # re_init_portage callback is for when package.use etc. are modified
        AdvancedEmergeDialog(package, self.setup_command, self.re_init_portage)

    def new_plugin_package_tab( self, name, callback, widget ):
        notebook = self.packagebook.notebook
        label = Gtk.Label(label=name)
        widget.show()
        page_num = notebook.append_page(widget, label)
        self.plugin_package_tabs[name] = [callback, label, page_num, widget]

    def del_plugin_package_tab( self, name ):
        notebook = self.packagebook.notebook
        widget = self.plugin_package_tabs.pop(name)[3]
        notebook.remove_page(notebook.page_num(widget))
        # the pages after it have moved
        for tab in self.plugin_package_tabs.values():
            tab[2] = notebook.page_num(tab[3])

    def plugin_settings_activate( self, widget ):
        """Shows the plugin settings window"""
        PluginGUI(self.plugin_manager)

    def configure_porthole(self, menuitem_widget):
        """Shows the Configuration GUI"""
        config_dialog = ConfigDialog()
        # it can change the emerge options
        config_dialog.window.connect("destroy", lambda widget: self.set_emerge_menu())

    def new_plugin_menuitem( self, label ):
        debug.dprint("MAINWINDOW: Adding new Menu Entry")
        if self.needs_plugin_menu == False:
            #Creates plugin Menu
            debug.dprint("MAINWINDOW: Enabling Plugin Menu")
            self.plugin_root_menu.show()
            self.needs_plugin_menu = True
        new_item = Gtk.MenuItem(label=label)
        new_item.show()
        self.plugin_menu.append( new_item )
        return new_item

    def del_plugin_menuitem( self, menuitem ):
        self.plugin_menu.remove( menuitem )
        if len(self.plugin_menu.get_children()) == 0:
            self.plugin_root_menu.hide()
            self.needs_plugin_menu = False

    def unmerge_btn(self, widget, sudo=False):
        """callback for the Unmerge button and menu entry to
        unmerge the currently selected package."""
        self.unmerge_packages(self.package_view.get_selected_packages(), sudo)

    def unmerge_packages(self, packages, sudo=False):
        """Unmerge the packages that are installed with one command."""
        packages = [package for package in packages if package.get_installed()]
        if not packages:
            return
        command = (config.Prefs.commands.unmerge + config.Prefs.emerge.get_string()
                   + " ".join(package.full_name for package in packages))
        self.setup_command(self.command_name(packages), self.add_root_prefix(command, sudo))

    def sync_tree(self, *widget):
        """Sync the portage tree and reload it when done."""
        sync = config.Prefs.globals.Sync
        if config.Prefs.emerge.verbose:
            sync += " --verbose"
        if config.Prefs.emerge.nospinner and sync.startswith("emerge "):
            sync += " --nospinner"
        if self.is_root:
            self.setup_command("Sync Portage Tree", sync)
        elif utils.can_sudo():
            self.setup_command("Sync Portage Tree", utils.root_prefix() + sync)
        else:
            self.check_for_root()

    def on_cancel_btn(self, widget):
        """cancel button callback function"""
        debug.dprint("MAINWINDOW: on_cancel_btn() callback")
        # terminate the thread, update_reader_thread() does the rest
        if self.reader:
            self.reader.please_die()
        self.set_cancel_btn(OFF)

    def on_window_state_event(self, widget, event):
        """Handler for window-state-event gtk callback.
        Just checks if the window is maximized or not"""
        if widget is not self.mainwindow: return False
        debug.dprint("MAINWINDOW: on_window_state_event(); event detected")
        if Gdk.WindowState.MAXIMIZED & event.new_window_state:
            config.Prefs.main.maximized = True
        else:
            config.Prefs.main.maximized = False

    def on_pane_notify(self, pane, gparamspec):
        if gparamspec.name == "position":
            # save hpane, vpane positions
            config.Prefs.main.hpane = self.hpane.get_position()
            config.Prefs.main.vpane = self.vpane.get_position()

    def get_selected_list(self):
        """creates self.packages_list, self.keyorder"""
        debug.dprint("MAINWINDOW: get_selected_list()")
        my_type = INDEX_TYPES[self.last_view_setting]
        if self.last_view_setting not in GROUP_SELECTABLE:
            debug.dprint("MAINWINDOW: get_selected_list() " + my_type + " view is not group selectable for emerge/upgrade commands")
            return False
        # create a list of packages to be upgraded
        self.packages_list = {}
        self.keyorder = []
        if self.loaded[my_type]:
            debug.dprint("MAINWINDOW: get_selected_list() '" + my_type + "' loaded")
            self.list_model = self.package_view.view_model[my_type]
            # read the my_type tree into a list of packages
            debug.dprint("MAINWINDOW: get_selected_list(); run list_model.foreach() len = " + str(len(self.list_model)))
            debug.dprint("MAINWINDOW: get_selected_list(); self.list_model = " +str(self.list_model))
            self.list_model.foreach(self.tree_node_to_list)
            debug.dprint("MAINWINDOW: get_selected_list(); list_model.foreach() Done")
            debug.dprint("MAINWINDOW: get_selected_list(); len(self.packages_list) = " + str(len(self.packages_list)))
            debug.dprint("MAINWINDOW: get_selected_list(); self.keyorder) = " + str(self.keyorder))
            return len(self.keyorder)>0
        else:
            debug.dprint("MAINWINDOW: get_selected_list() " + my_type + " not loaded")
            return False

    def upgrade_packages(self, widget):
        """Upgrade selected packages that have newer versions available."""
        if self.last_view_setting in GROUP_SELECTABLE:
            if not self.get_selected_list():
                debug.dprint("MAINWINDOW: upgrade_packages(); No packages were selected")
                return
            debug.dprint("MAINWINDOW: upgrade_packages(); packages were selected")
            if not self.is_root and not config.Prefs.emerge.pretend and not utils.can_sudo():
                # display not root dialog and return.
                self.check_for_root()
                return
            selected = [self.packages_list[key] for key in self.keyorder]
            # do not add the dependencies to the world file
            for in_world in (True, False):
                packages = [package for package in selected if package.in_world == in_world]
                if not packages:
                    continue
                options = self.emerge_options(*packages)
                if not in_world and not config.Prefs.emerge.oneshot:
                    options += config.Prefs.commands.options("oneshot")[1:]
                command = config.Prefs.commands.emerge + options + " ".join(package.full_name for package in packages)
                if not self.setup_command(self.command_name(packages), self.add_root_prefix(command)):
                    return
        else:
            debug.dprint("MAIN: Upgrades not loaded; upgrade world?")
            self.upgrades_loaded_dialog = YesNoDialog(_("Upgrade requested"),
                    self.mainwindow,
                    _("Do you want to upgrade all packages in your world file?"),
                     self.upgrades_loaded_dialog_response)

    def tree_node_to_list(self, model, path, iter):
        """callback function from Gtk.TreeModel.foreach(),
           used to add packages to the self.packages_list, self.keyorder lists"""
        if model.get_value(iter, PACKAGE_MODEL_ITEM["checkbox"]):
            name = model.get_value(iter, PACKAGE_MODEL_ITEM["name"])
            if name not in self.keyorder and name != _("Upgradable dependencies:"):
                self.packages_list[name] = model.get_value(iter, PACKAGE_MODEL_ITEM["package"])
                self.keyorder = [name] + self.keyorder
        return False


    def upgrades_loaded_dialog_response(self, widget, response):
        """ Get and parse user's response """
        if response == 0: # Yes was selected; upgrade all
            self.setup_command('world', self.add_root_prefix(
                config.Prefs.commands.emerge + config.Prefs.commands.options("update").rstrip()
                + config.Prefs.emerge.get_string() + config.Prefs.commands.world))
        else:
            # load the upgrades view to select which packages
            self.widget["view_filter"].set_active(SHOW_UPGRADE)
        # get rid of the dialog
        self.upgrades_loaded_dialog.destroy()

    def load_descriptions_list(self):
        """ Load a list of all descriptions for searching """
        if self.desc_dialog:  # it is loading them already
            return
        self.desc_dialog = SingleButtonDialog(_("Please Wait!"),
                self.mainwindow,
                _("Loading package descriptions..."),
                self.desc_dialog_response, "_Cancel", True)
        debug.dprint("MAINWINDOW: load_descriptions_list(); starting self.desc_thread")
        db.db.load_descriptions()
        if db.db.desc_loaded:  # they were read from the saved file
            self.desc_thread_update({'done': True, 'cancelled': False, 'count': 0})

    def desc_dialog_response(self, widget, response):
        """ Get response from description loading dialog """
        # kill the update thread
        db.db.cancell_desc_update()
        self.close_desc_dialog()

    def close_desc_dialog(self):
        dialog, self.desc_dialog = self.desc_dialog, None
        dialog.destroy()

    def desc_thread_update(self, args):
        """ Update status of description loading process """
        if not self.desc_dialog:  # nothing is waiting for them
            return
        if args['done']:
            self.close_desc_dialog()
            if not args['cancelled']:
                # search with descriptions
                self.package_search(None)
        elif args['count']:
            fraction = min(1.0, args['count'] / len(db.db.list))
            self.desc_dialog.progbar.set_text(str(int(fraction * 100)) + "%")
            self.desc_dialog.progbar.set_fraction(fraction)

    def package_search(self, widget=None):
        """Search package db with a string and display results."""
        self.clear_package_detail()
        if not db.db.desc_loaded and config.Prefs.main.search_desc:
            self.load_descriptions_list()
            return
        tmp_search_term = self.wtree.get_object("search_entry").get_text()
        if tmp_search_term:
            # change view and statusbar so user knows it's searching.
            # This won't actually do anything unless we thread the search.
            self.loaded["Search"] = True # or else v_f_c() tries to call package_search again
            self.widget["view_filter"].set_active(SHOW_SEARCH)
            if config.Prefs.main.search_desc:
                self.set_statusbar2(_("Searching descriptions for %s") % tmp_search_term)
            else:
                self.set_statusbar2(_("Searching for %s") % tmp_search_term)
            if self.search_thread:
                self.search_thread.please_die()
            # call the thread
            self.search_thread = SearchReader(db.db.list, config.Prefs.main.search_desc, tmp_search_term, db.db.descriptions)
            self.search_thread.callback = Dispatcher(self.search_done, self.search_thread)
            self.search_thread.start()
            # the filters can take a while when they are used for all packages
            GLib.timeout_add(500, self.show_search_progress, self.search_thread)

    def show_search_progress(self, search_thread):
        """show how much of the packages are searched, until the search is done"""
        if search_thread is not self.search_thread:
            return False
        self.set_statusbar2(_("Searching for %(term)s: %(percent)d%%") % {
            'term': search_thread.tmp_search_term, 'percent': 100 * search_thread.count // len(search_thread.db_list)})
        return True

    def show_search_menu(self, entry, position, event):
        """show the filters that can be used in the search entry"""
        menu = Gtk.Menu()
        for label, text in [
            (_("With a use flag"), "use:"),
            (_("Available for an architecture"), "arch:~" + portage_lib.get_arch()),
            (_("Installed"), "is:installed"),
            (_("Stable"), "is:stable"),
            (_("Testing"), "is:testing"),
            (_("Masked"), "is:masked"),
        ]:
            item = Gtk.MenuItem(label="%s   (%s)" % (label, text))
            item.connect("activate", self.add_search_filter, entry, text)
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(entry)
        menu.popup_at_widget(entry, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, event)
        self.search_menu = menu

    def add_search_filter(self, menuitem, entry, text):
        """add the text to the search entry"""
        old = entry.get_text().strip()
        entry.set_text((old + " " if old else "") + text)
        entry.grab_focus()
        entry.set_position(-1)

    # start of search callback
    def search_done( self, search_thread ):
            """show the search results from the search thread"""
            search_thread.join()
            if search_thread is not self.search_thread: # a new search was started
                return
            self.search_thread = None
            package_list = search_thread.package_list
            count = search_thread.pkg_count
            search_term = search_thread.search_term
            # in case the search view was already active
            self.update_statusbar(SHOW_SEARCH)
            self.pkg_list["Search"][search_term] = package_list
            self.pkg_count["Search"][search_term] = count
            #Add the current search item & select it
            self.category_view.populate(list(self.pkg_list["Search"].keys()), True, self.pkg_count["Search"])
            iter = self.category_view.model.get_iter_first()
            while iter != None:
                if self.category_view.model.get_value(iter, 1) == search_term:
                    selection = self.category_view.get_selection()
                    selection.select_iter(iter)
                    break
                iter = self.category_view.model.iter_next(iter)
            if count == 1: # then select it
                self.current_pkg_name["Search"] = list(package_list.keys())[0]
            self.category_view.last_category = search_term
            self.category_changed(search_term)

    def help_contents(self, widget):
        """Show the help file contents."""
        load_help_page('index.html')

    def about(self, widget):
        """Show about dialog."""
        AboutDialog()

    def packages_ready(self, names):
        """portage needed so long for some ebuilds of these packages that they were
        displayed without them, but now there is more known"""
        debug.dprint("MAINWINDOW: packages_ready(); %s" % names)
        for name in names:
            package = db.db.get_package(name)
            if package:
                package.forget_info()
        self.package_view.update_packages(names)
        package = self.packagebook.package
        if package and package.full_name in names:
            package.forget_info()
            self.packagebook.set_package(package)

    def refresh(self):
        """Refresh PackageView"""
        debug.dprint("MAINWINDOW: refresh()")
        mode = self.widget["view_filter"].get_active()
        if mode in [SHOW_SEARCH]:
            self.category_changed(self.current_search)
        else:
            self.category_changed(self.current_cat_name[INDEX_TYPES[mode]])

    def category_changed(self, category):
        """Catch when the user changes categories."""
        mode = self.widget["view_filter"].get_active()
        # log the new category for reloads
        if mode not in [SHOW_SEARCH]: #, SHOW_UPGRADE, SHOW_SETS]:
            self.current_cat_name[INDEX_TYPES[mode]] = category
            self.current_cat_cursor[INDEX_TYPES[mode]] = self.category_view.get_cursor()
        else:
            self.current_search = category
        if not self.reload:
            self.current_pkg_cursor["All"] = None
            self.current_pkg_cursor["Installed"] = None
        self.clear_package_detail()
        if mode == SHOW_SEARCH:
            packages = self.pkg_list["Search"].get(category)
            # if search was a package name, select that one
            # (searching for 'python' for example would benefit)
            self.package_view.populate(packages, category)
        elif not category:
            debug.dprint('MAINWINDOW: category_changed(); category=False')
            self.current_pkg_name[INDEX_TYPES[mode]] = None
            self.current_pkg_cursor[INDEX_TYPES[mode]] = None
            self.current_pkg_path[INDEX_TYPES[mode]] = None
            self.package_view.populate(None)
        elif mode in [SHOW_UPGRADE, SHOW_DEPRECATED, SHOW_SETS]:
            packages = self.pkg_list[INDEX_TYPES[mode]].get(category)
            self.package_view.populate(packages, self.current_pkg_name[INDEX_TYPES[mode]])
        elif mode == SHOW_ALL:
            packages = db.db.categories.get(category)
            self.package_view.populate(packages, self.current_pkg_name["All"])
        elif mode == SHOW_INSTALLED:
            packages = db.db.installed.get(category)
            self.package_view.populate(packages, self.current_pkg_name["Installed"])
        else:
            raise ValueError("Unknown category_changed() mode: %s" % mode)

    def clear_package_detail(self):
        self.packagebook.clear_notebook()
        self.set_package_actions_sensitive(False)


    def package_changed(self, package):
        """Catch when the user changes packages."""
        debug.dprint("MAINWINDOW: package_changed()")
        if not package or package.full_name == _("None"):
            self.clear_package_detail()
            self.current_pkg_name[INDEX_TYPES[0]] = ''
            self.current_pkg_cursor[INDEX_TYPES[0]] = self.package_view.get_cursor()
            self.current_pkg_path[INDEX_TYPES[0]] = self.current_pkg_cursor[INDEX_TYPES[0]][0]
            return
        # log the new package for db reloads
        x = self.widget["view_filter"].get_active()
        self.current_pkg_name[INDEX_TYPES[x]] = package.get_name()
        self.current_pkg_cursor[INDEX_TYPES[x]] = self.package_view.get_cursor()
        debug.dprint("MAINWINDOW: package_changed(); new cursor = " + str(self.current_pkg_cursor[INDEX_TYPES[x]]))
        self.current_pkg_path[INDEX_TYPES[x]] = self.current_pkg_cursor[INDEX_TYPES[x]][0]
        # the notebook must be sensitive before anything is displayed
        # in the tabs, especially the deps_view
        self.set_package_actions_sensitive(True, package)
        self.packagebook.set_package(package)

    def view_filter_changed(self, widget):
        """Update the treeviews for the selected filter"""
        x = widget.get_active()
        debug.dprint("MAINWINDOW: view_filter_changed(); x = %d" %x)
        # remember what was selected, filling the views changes the selection
        cat = self.current_search if x == SHOW_SEARCH else self.current_cat_name[INDEX_TYPES[x]]
        pack = self.current_pkg_name[INDEX_TYPES[x]]
        self.update_statusbar(x)
        cat_scroll = self.wtree.get_object("category_scrolled_window")
        self.category_view.set_search(False)
        self.clear_package_detail()
        sort_categories = False

        if x in (SHOW_INSTALLED, SHOW_ALL):
            if x == SHOW_ALL:
                items = list(db.db.categories.keys())
                count = db.db.pkg_count
            else:
                items = list(db.db.installed.keys())
                count = db.db.installed_pkg_count
            self.category_view.populate(items, True, count)
            cat_scroll.show()
            debug.dprint("MAINWINDOW: view_filter_changed(); reset package_view")
            self.package_view.set_view(PACKAGES)
            debug.dprint("MAINWINDOW: view_filter_changed(); init package_view")
            self.package_view._init_view()
            debug.dprint("MAINWINDOW: view_filter_changed(); reselect category & package")
        elif x == SHOW_SEARCH:
            self.category_view.set_search(True)
            if not self.loaded[INDEX_TYPES[x]]:
                self.set_package_actions_sensitive(False, None)
                self.category_view.populate(list(self.pkg_list[INDEX_TYPES[x]].keys()), True, self.pkg_count[INDEX_TYPES[x]])
                self.package_search(None)
                self.loaded[INDEX_TYPES[x]] = True
            else:
                self.category_view.populate(list(self.pkg_list[INDEX_TYPES[x]].keys()), True, self.pkg_count[INDEX_TYPES[x]])
            cat_scroll.show()
            debug.dprint("MAIN: Showing search results")
            self.package_view.set_view(SEARCH)
        elif x in [SHOW_UPGRADE, SHOW_DEPRECATED, SHOW_SETS]:
            debug.dprint("MAINWINDOW: view_filter_changed(); '" + INDEX_TYPES[x] + "' selected")
            cat_scroll.show()
            sort_categories = True  # all need to be sorted for them to be displayed in the tree correctly
            if x == SHOW_UPGRADE:
                self.package_view.set_view(UPGRADABLE)
            elif x == SHOW_DEPRECATED:
                self.package_view.set_view(DEPRECATED)
            else:
                self.package_view.set_view(SETS)
            if not self.loaded[INDEX_TYPES[x]]:
                debug.dprint("MAINWINDOW: view_filter_changed(); calling load_reader_list('" + INDEX_TYPES[x] + "') reader_running = %s ********************************" %self.reader_running)
                self.load_reader_list(INDEX_TYPES[x])
                self.category_view.clear()
                debug.dprint("MAINWINDOW: view_filter_changed(); back from load_reader_list('" + INDEX_TYPES[x] + "')")
            else:
                debug.dprint("MAINWINDOW: view_filter_changed(); calling category_view.populate() with categories:" + str(list(self.pkg_list[INDEX_TYPES[x]].keys())))
                self.category_view.populate(list(self.pkg_list[INDEX_TYPES[x]].keys()), sort_categories, self.pkg_count[INDEX_TYPES[x]])
            debug.dprint("MAINWINDOW: view_filter_changed(); init package_view")
            self.package_view._init_view()

        self.package_view.clear() # it still has the packages of the last category
        debug.dprint("MAINWINDOW: view_filter_changed(); reselect category & package (maybe)")
        if cat != None: # and pack != None:
            self.select_category_package(cat, pack, x)
        # clear the notebook tabs
        debug.dprint("MAINWINDOW: view_filter_changed(); last_view_setting " + str(self.last_view_setting) + " changed: x = " + str(x))
        self.last_view_setting = x

    def select_category_package(self, cat, pack, x):
        debug.dprint("MAINWINDOW: select_category_package(): %s/%s, x = %s" % (cat, pack,INDEX_TYPES[x]))
        model = self.category_view.get_model()
        iter = model.get_iter_first()
        catpath = None
        if  cat and '-' in cat: # x in [SHOW_INSTALLED, SHOW_ALL, SHOW_UPGRADE] and
            # find path of category
            catmaj, catmin = cat.split("-",1)
            debug.dprint("catmaj, catmin = %s, %s" % (catmaj, catmin))
            while iter:
                debug.dprint("value at iter %s: %s" % (iter, model.get_value(iter, 0)))
                if catmaj == model.get_value(iter, 0):
                    kids = model.iter_n_children(iter)
                    while kids: # this will count backwards, but hey so what
                        kiditer = model.iter_nth_child(iter, kids - 1)
                        if catmin == model.get_value(kiditer, 0):
                            catpath = model.get_path(kiditer)
                            break
                        kids -= 1
                    if catpath:
                        debug.dprint("found value at iter %s: %s" % (iter, model.get_value(kiditer, 0)))
                        break
                iter = model.iter_next(iter)
        elif cat: #elif x in [SHOW_SEARCH, SHOW_DEPRECATED, SHOW_SETS]:
            while iter:
                if cat == model.get_value(iter, 0):
                    catpath = model.get_path(iter)
                    break
                iter = model.iter_next(iter)
        #    catpath = 'Sure, why not?'
        else: debug.dprint("MAINWINDOW: select_category_package(): bad category?")
        if catpath:
            self.category_view.expand_to_path(catpath)
            self.category_view.last_category = None # so it thinks it's changed
            self.category_view.set_cursor(catpath)
            # now reselect whatever package we had selected
            model = self.package_view.get_model()
            iter = model.get_iter_first()
            path = None
            while iter and pack:
                if model.get_value(iter, 0).split('/')[-1] == pack:
                    path = model.get_path(iter)
                    self.package_view._last_selected = None
                    self.package_view.set_cursor(path)
                    break
                iter = model.iter_next(iter)
            if not path:
                debug.dprint("MAINWINDOW: select_category_package(): no package found")
                self.clear_package_detail()
        else:
            debug.dprint("MAINWINDOW: select_category_package(): no category path found")
            self.clear_package_detail()

    def load_reader_list(self, reader):
        self.reader_progress = 1
        # package list is not loaded, create dialog and load them
        self.set_statusbar2(_("Generating '%s' packages list...") %READER_NAMES[reader])
        # create reader thread for loading the packages
        if self.reader_running:
            debug.dprint("MAINWINDOW: load_reader_list(); thread already running!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
            return
        debug.dprint("MAINWINDOW: load_reader_list(); starting thread")
        if reader == "Deprecated":
            self.reader = DeprecatedReader(list(db.db.installed.items()))
        elif reader == "Upgradable":
            self.reader = UpgradableListReader(list(db.db.installed.items()))
        elif reader == "Sets":
            self.reader = SetListReader()

        self.reader.start()
        self.reader_running = True
        debug.dprint("MAINWINDOW: load_reader_list(); reader_running set to True")
        self.build_deps = False
        # add a timeout to check if thread is done
        GLib.timeout_add(200, self.update_reader_thread)
        self.set_cancel_btn(ON)


    def update_reader_thread(self):
        """ Find out if thread is finished """
        reader = self.reader
        if not reader.is_alive():
            debug.dprint("MAINWINDOW: update_reader_thread(): %s reader finished" % reader.reader_type)
            reader.join()
            self.reader_running = False
            self.progress_done(True)
            # it is not done if an unexpected error stopped it
            if reader.done and not reader.cancelled:
                self.pkg_list[reader.reader_type] = reader.pkg_dict
                self.pkg_count[reader.reader_type] = reader.pkg_count
                debug.dprint("MAINWINDOW: update_reader_thread(): pkg_count = " + str(self.pkg_count))
                self.loaded[reader.reader_type] = True
                # show it, or start the next reader if the user changed the view in the meantime
                if self.last_view_setting in GROUP_SELECTABLE:
                    self.view_filter_changed(self.widget["view_filter"])
            return False
        if reader.cancelled or reader.progress < 2:
            # Still building system package list nothing to do
            return True
        # statusbar hack, should probably be converted to use a Dispatcher callback
        if self.reader_progress == 1:
            self.set_statusbar2(_("Searching for '%s' packages...") % READER_NAMES[reader.reader_type])
            self.reader_progress = 2
        fraction = min(1.0, reader.count / max(1, db.db.installed_count))
        self.progressbar.set_text(str(int(fraction * 100)) + "%")
        self.progressbar.set_fraction(fraction)
        if fraction == 1 and not self.build_deps:
            self.build_deps = True
            self.set_statusbar2(_("Building Package List"))
        return True

    def progress_done(self, button_off=False):
        """clears the progress bar"""
        if button_off:
            self.set_cancel_btn(OFF)
        self.progressbar.set_text("")
        self.progressbar.set_fraction(0)
        self.status_root = _("Done: ")
        self.set_statusbar2(self.status_root)

    def set_cancel_btn(self, state):
            self.wtree.get_object("btn_cancel").set_sensitive(state)

    def update_statusbar(self, mode):
        """Update the statusbar for the selected filter"""
        text = ""
        if mode == SHOW_ALL:
            if not db.db:
                debug.dprint("MAINWINDOW: attempt to update status bar with no db assigned")
            else:
                text = (_("%(pack)d packages in %(cat)d categories")
                        % {'pack':len(db.db.list), 'cat':len(db.db.categories)})
        elif mode == SHOW_INSTALLED:
            if not db.db:
                debug.dprint("MAINWINDOW: attempt to update status bar with no db assigned")
            else:
                text = (_("%(pack)d packages in %(cat)d categories")
                        % {'pack':db.db.installed_count, 'cat':len(db.db.installed)})
        elif mode in [SHOW_SEARCH, SHOW_DEPRECATED, SHOW_SETS]:
            text = ''
        elif mode == SHOW_UPGRADE:
            if not self.reader:
                debug.dprint("MAINWINDOW: attempt to update status bar with no reader thread assigned")
            else:
                text = ''

        self.set_statusbar2(self.status_root + text)

    def set_package_actions_sensitive(self, enabled, package = None):
        """Sets package action buttons/menu items to sensitive or not"""
        self.widget["emerge_package1"].set_sensitive(enabled)
        self.widget["adv_emerge_package1"].set_sensitive(enabled)
        self.widget["btn_emerge"].set_sensitive(enabled)
        self.widget["btn_adv_emerge"].set_sensitive(enabled)
        installed = bool(enabled and package.get_installed())
        self.widget["btn_unmerge"].set_sensitive(installed)
        self.widget["unmerge_package1"].set_sensitive(installed)
        self.packagebook.notebook.set_sensitive(enabled)

    def size_update(self, widget, event):
        """ Store the window and pane positions """
        config.Prefs.main.width = event.width
        config.Prefs.main.height = event.height
        pos = widget.get_position()
        # note: event has x and y attributes but they do not give the same values as get_position().
        config.Prefs.main.xpos = pos[0]
        config.Prefs.main.ypos = pos[1]

    def open_log(self, widget):
        """ Open a log of a previous emerge in a new terminal window """
        newterm = ProcessManager(utils.environment(), True)
        newterm.do_open(widget)

    def custom_run(self, widget):
        """ Run a custom command in the terminal window """
        RunDialog(self.setup_command, run_anyway=True)

    def re_init_portage(self, *widget):
        """re-initializes the imported portage modules in order to see changines in any config files
        e.g. /etc/make.conf USE flags changed"""
        portage_lib.reload_portage()
        self.view_filter_changed(self.widget["view_filter"])

    def quit(self, widget):
        if not self.confirm_delete():
            self.goodbye(None)
        return

    def goodbye(self, widget):
        """Main window quit function"""
        debug.dprint("MAINWINDOW: goodbye(); quiting now")
        Gtk.main_quit()

    def confirm_delete(self, widget = None, *event):
        """Check that there are no running processes & confirm the kill before doing it"""
        if self.process_manager.task_completed:
            timer = self.process_manager.window and self.process_manager.process_queue.queue_timer
            if timer and timer.start_at and self.process_manager.process_queue.pending_commands():
                message = timer.describe() + "\n\n" + _("It will not start if you close Porthole now, but the commands "
                                                         "are kept for the next time. Close Porthole?")
                if message_dialog(self.mainwindow, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO,
                                  message) != Gtk.ResponseType.YES:
                    return True
            self.process_manager.allow_delete = True
            return False
        err = _("Confirm: Kill the Running Process in the Terminal")
        result = message_dialog(self.mainwindow, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO, err)
        if result != Gtk.ResponseType.YES:
            debug.dprint("TERMINAL: kill(); not killing")
            return True
        if self.process_manager.kill_process(None, False):
            debug.dprint("MAINWINDOW: process killed, destroying window")
            self.process_manager.allow_delete = True
            self.process_manager.window.hide()
        return False

