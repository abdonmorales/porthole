#!/usr/bin/env python3

'''
    Porthole Configuration Dialog
    Allows the user to Configure Porthole

    Copyright (C) 2005 - 2008 Brian Dolbec, Thomas Iorns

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

gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gdk, Gtk

from porthole import config
from porthole.backends import portage_lib
from porthole.loaders.loaders import load_help_page
from porthole.utils import debug
from porthole.utils.glade import load_glade


def parse_color(spec):
    """returns the Gdk.Color for the color string, or black if it is not valid"""
    return Gdk.color_parse(spec) or Gdk.Color(0, 0, 0)

def default_colors():
    """returns the (foreground, background) Gdk.Colors of a text view"""
    context = Gtk.TextView().get_style_context()
    context.add_class(Gtk.STYLE_CLASS_VIEW)
    colors = []
    for name, default in (("theme_text_color", "black"), ("theme_base_color", "white")):
        found, rgba = context.lookup_color(name)
        colors.append(rgba.to_color() if found else parse_color(default))
    return colors

class ConfigDialog:
    """Class to display a GUI for configuring Porthole"""

    def __init__(self):
        """ Initialize Config GUI """

        # Parse glade file
        self.wtree = load_glade("config.glade", "config")

        # register callbacks
        callbacks = {
            "on_config_response" : self.on_config_response,
            "on_color_set" : self.on_color_set,
            "on_color_clicked" : self.on_color_clicked,
            "on_enable_archlist_toggled" : self.toggle_archlist,
            "on_globals_use_custom_browser_toggled" : self.toggle_browser_table,
        }

        self.window = self.wtree.get_object("config")
        self.KeywordsFrame = self.wtree.get_object("archlist_frame")
        self.wtree.connect_signals(callbacks)

        # Hide widgets which haven't been implemented yet
        self.hide_widgets()

        # build list of widgets and equivalent prefs
        self.build_widget_lists()

        # set widget values to values in prefs
        self.set_widget_values()

    #-----------------------------------------------
    # GUI Callback function definitions start here
    #-----------------------------------------------

    def on_config_response(self, dialog_widget, response_id):
        """ Parse dialog response (ok, cancel, apply or help clicked) """
        debug.dprint("CONFIGDIALOG: on_config_response(): response_id '%s'" % response_id)
        if response_id == Gtk.ResponseType.OK:
            self.apply_widget_values()
            self.window.destroy()
        elif response_id == Gtk.ResponseType.CANCEL:
            self.window.destroy()
        elif response_id == Gtk.ResponseType.APPLY:
            self.apply_widget_values()
        elif response_id == Gtk.ResponseType.HELP:
            #Display help file with web browser
            load_help_page('customize.html')
        else:
            pass

    def on_color_clicked(self, button_widget, event):
        """ Make sure colour dialog doesn't show alpha choice """
        debug.dprint("CONFIGDIALOG: on_color_clicked()")
        if event.button == 1: # primary mouse button
            button_widget.set_use_alpha(False)
            return False # continue to build colour selection dialog
        if event.button == 3: # secondary mouse button
            if button_widget.get_alpha() > 40000:
                button_widget.set_alpha(32767)
                button_widget.set_use_alpha(True)
                name = Gtk.Buildable.get_name(button_widget)
                if name == 'default_fg':
                    button_widget.set_color(self.default_textview_fg)
                elif name == 'default_bg':
                    button_widget.set_color(self.default_textview_bg)
                else:
                    ext = name[-3:]
                    color = self.wtree.get_object('default' + ext).get_color()
                    button_widget.set_color(color)
                self.on_color_set(button_widget)
                return True
            else:
                button_widget.set_alpha(65535)
                button_widget.set_use_alpha(False)
                self.on_color_set(button_widget)
                return True

    def on_color_set(self, button_widget):
        debug.dprint("CONFIGDIALOG: on_color_set()")
        # if button is default-button: change colour in all buttons using default.
        color = button_widget.get_color()
        ext = None
        name = Gtk.Buildable.get_name(button_widget)
        if name == 'default_fg':
            ext = "fg"
        elif name == 'default_bg':
            ext = "bg"
        if not ext or not hasattr(self, 'tagnamelist'):
            return
        for name in self.tagnamelist:
            widget = self.wtree.get_object('_'.join([name, ext]))
            if widget and widget is not button_widget:
                if widget.get_alpha() < 40000:
                    widget.set_color(color)

    #------------------------------------------
    # Support function definitions start here
    #------------------------------------------

    def hide_widgets(self):
        # hide unimplemented widgets
        hidelist = [ # widget names
            'label_custom_editor',
            'custom_editor_command',
            'main_font_box',
            'lang_box',
            'sample_scrolled_window_1',
            'sample_label_1',
            'sample_scrolled_window_2',
            'sample_label_2',
        ]
        for name in hidelist:
            widget = self.wtree.get_object(name)
            if widget:
                widget.hide()
        # hide unimplemented notebook tabs
        removelist = [ # [notebook, tab to remove]
            ['terminal_notebook', 'filter_tab'],
            ['main_window_notebook', 'category_view_tab'],
            ['main_window_notebook', 'package_view_tab'],
        ]
        for notebook, tab in removelist:
            notewidget = self.wtree.get_object(notebook)
            tabwidget = self.wtree.get_object(tab)
            tabnum = notewidget.page_num(tabwidget)
            notewidget.remove_page(tabnum)
        return

    def build_widget_lists(self):
        """ Build lists of widgets and equivalent prefs """
        self.tagnamelist = ['command', 'emerge', 'error', 'info', 'caution',
            'warning', 'note', 'linenumber', 'default']
        self.xtermtaglist = ['black', 'red', 'green', 'yellow', 'blue',
            'magenta', 'cyan', 'white']
        self.viewoptions = ['downgradable_fg', 'upgradable_fg', 'normal_fg', 'normal_bg']
        self.checkboxes = [
            ['summary', 'showtable'],
            ['summary', 'showkeywords'],
            ['summary', 'showavailable'],
            ['summary', 'showinstalled'],
            ['summary', 'showlongdesc'],
            ['summary', 'showuseflags'],
            ['summary', 'showlicense'],
            ['summary', 'showurl'],
            ['emerge', 'pretend'],
            ['emerge', 'verbose'],
            ['emerge', 'nospinner'],
            ['emerge', 'fetch'],
            ['emerge', 'update'],
            ['emerge', 'oneshot'],
            ['emerge', 'noreplace'],
            ['globals', 'enable_archlist'],
            ##['globals', 'enable_all_keywords'],
            ['globals', 'use_custom_browser'],
            ['advemerge', 'show_make_conf_button'],
        ]
        self.syncmethods = config.Prefs.globals.Sync_methods

    def set_widget_values(self):
        """ Set widget attributes based on prefs """

        # Display current CPU architecture
        widget = self.wtree.get_object('current_arch')
        widget.set_label(config.Prefs.myarch)

        # Terminal Color Tags
        default = config.Prefs.TAG_DICT['default']
        self.default_textview_fg, self.default_textview_bg = default_colors()
        if default[0]: default_fg = parse_color(default[0])
        else: default_fg = self.default_textview_fg
        if default[1]: default_bg = parse_color(default[1])
        else: default_bg = self.default_textview_bg

        for name in self.tagnamelist:
            color = config.Prefs.TAG_DICT[name][0] # fg
            widget = self.wtree.get_object(name + '_fg')
            if widget:
                if color:
                    widget.set_color(parse_color(color))
                else:
                    widget.set_color(default_fg)
                    widget.set_alpha(32767) # to show it's using the default value
                    widget.set_use_alpha(True)
            color = config.Prefs.TAG_DICT[name][1] # bg
            widget = self.wtree.get_object(name + '_bg')
            if widget:
                if color:
                    widget.set_color(parse_color(color))
                else:
                    widget.set_color(default_bg)
                    widget.set_alpha(32767) # to show it's using the default value
                    widget.set_use_alpha(True)

        # Terminal Font:
        widget = self.wtree.get_object('terminal_font')
        if widget:
            if config.Prefs.terminal.font:
                widget.set_font_name(config.Prefs.terminal.font)
            self.terminal_font = widget.get_font_name()

        # Default XTerm colours:
        for name in self.xtermtaglist:
            color = config.Prefs.TAG_DICT['fg_' + name][0]
            widget = self.wtree.get_object('fg_' + name)
            if widget:
                if color:
                    widget.set_color(parse_color(color))
                else: # this should never happen, but just in case...
                    widget.set_color(parse_color(name))
            color = config.Prefs.TAG_DICT['bg_' + name][1]
            widget = self.wtree.get_object('bg_' + name)
            if widget:
                if color:
                    widget.set_color(parse_color(color))
                else: # this should never happen, but just in case...
                    widget.set_color(parse_color(name))

        # View Colours
        for name in self.viewoptions:
            color = getattr(config.Prefs.views, name)
            widget = self.wtree.get_object(name)
            if widget:
                if color:
                    widget.set_color(parse_color(color))
                else:
                    widget.set_color(default_fg)

        # Checkboxes:
        for category, name in self.checkboxes:
            widget = self.wtree.get_object('_'.join([category, name]))
            debug.dprint("CONFIGDIALOG: set_widget_values(); Checkboxes: widget = %s" %('_'.join([category, name])))
            if widget:
                active = getattr(getattr(config.Prefs, category), name)
                debug.dprint(str(active))
                if active == []:
                    active = False
                widget.set_active(active)
            else:
                debug.dprint("CONFIGDIALOG: set_widget_values(); Checkboxes: widget = %s not found!" %('_'.join([category, name])))

        # Sync combobox
        store = Gtk.ListStore(str)
        widget = self.wtree.get_object('sync_combobox')
        if widget:
            commands = [command for command, label in self.syncmethods if not command.startswith('#')]
            for command in commands:
                store.append([command])
            widget.set_model(store)
            cell = Gtk.CellRendererText()
            widget.pack_start(cell, True)
            widget.add_attribute(cell, 'text', 0)
            if config.Prefs.globals.Sync in commands:
                widget.set_active(commands.index(config.Prefs.globals.Sync))

        # Custom Command History
        for x in [1, 2, 3, 4, 5]:
            widget = self.wtree.get_object('history' + str(x))
            if widget:
                widget.set_text(self.get_history(x))

        # custom browser command
        widget = self.wtree.get_object('custom_browser_command')
        if widget:
            command = config.Prefs.globals.custom_browser_command
            if command:
                widget.set_text(command)
            if not config.Prefs.globals.use_custom_browser:
                self.wtree.get_object('custom_browser_table').set_sensitive(False)

        # gui su client command
        widget = self.wtree.get_object('su_client')
        if widget:
            command = config.Prefs.globals.su
            if command:
                widget.set_text(command)

        # build the arch list widget
        self.build_archlist_widget()


    def apply_widget_values(self):
        """ Set prefs from widget values """
        # Terminal Color Tags
        for name in self.tagnamelist:
            widget = self.wtree.get_object(name + '_fg')
            if widget:
                color = widget.get_color()
                alpha = widget.get_alpha()
                #debug.dprint("CONFIGDIALOG: '%s_fg': previous value: '%s'" % (name, config.Prefs.TAG_DICT[name][0]))
                if alpha > 40000: # colour set
                    #debug.dprint("CONFIGDIALOG: setting to '%s'" % self.get_color_spec(color))
                    config.Prefs.TAG_DICT[name][0] = self.get_color_spec(color)
                else: # use default
                    #debug.dprint("CONFIGDIALOG: setting to ''")
                    config.Prefs.TAG_DICT[name][0] = ''
            widget = self.wtree.get_object(name + '_bg')
            if widget:
                color = widget.get_color()
                alpha = widget.get_alpha()
                #debug.dprint("CONFIGDIALOG: '%s_bg': previous value: '%s'" % (name, config.Prefs.TAG_DICT[name][1]))
                if alpha > 40000:
                    #debug.dprint("CONFIGDIALOG: setting to '%s'" % self.get_color_spec(color))
                    config.Prefs.TAG_DICT[name][1] = self.get_color_spec(color)
                else:
                    #debug.dprint("CONFIGDIALOG: setting to ''")
                    config.Prefs.TAG_DICT[name][1] = ''

        # Terminal Font:
        widget = self.wtree.get_object('terminal_font')
        if widget and self.terminal_font != widget.get_font_name():
            config.Prefs.terminal.font = widget.get_font_name()

        # Default XTerm colours:
        for name in self.xtermtaglist:
            widget = self.wtree.get_object('fg_' + name)
            if widget:
                color = widget.get_color()
                if color:
                    config.Prefs.TAG_DICT['fg_' + name][0] = self.get_color_spec(color)
            widget = self.wtree.get_object('bg_' + name)
            if widget:
                color = widget.get_color()
                if color:
                    config.Prefs.TAG_DICT['bg_' + name][1] = self.get_color_spec(color)
                else: # this should never happen, but just in case...
                    widget.set_color(parse_color(name))

        # View Colours
        for name in self.viewoptions:
            widget = self.wtree.get_object(name)
            if widget:
                color = widget.get_color()
                alpha = widget.get_alpha()
                if alpha:
                    setattr(config.Prefs.views, name, self.get_color_spec(color))
                else:
                    setattr(config.Prefs.views, name, '')

        # Checkboxes:
        for category, name in self.checkboxes:
            debug.dprint("CONFIGDIALOG: apply_widget_values(); name = %s" %name)
            widget = self.wtree.get_object('_'.join([category, name]))
            if widget:
                #debug.dprint("CONFIGDIALOG: apply_widget_values(); name = %s widget found" %name)
                active = widget.get_active()
                setattr(getattr(config.Prefs, category), name, active)
                if name == 'enable_archlist' and active:
                    archlist = []
                    keyword = ''
                    for item in self.kwList:
                        keyword = item[1]
                        if item[0].get_active():
                            debug.dprint(item[1])
                            archlist.append(keyword)
                    debug.dprint("CONFIGDIALOG: new archlist = %s" %str(archlist))
                    config.Prefs.globals.archlist = archlist[:]


        # Sync combobox
        widget = self.wtree.get_object('sync_combobox')
        if widget:
            model = widget.get_model()
            iter = widget.get_active_iter()
            sync_command = model.get_value(iter, 0) if iter else None
            for command, label in self.syncmethods:
                if command == sync_command:
                    config.Prefs.globals.Sync = command
                    config.Prefs.globals.Sync_label = label
                    break

        # Custom Command History
        for x in [1, 2, 3, 4, 5]:
            widget = self.wtree.get_object('history' + str(x))
            if widget:
                text = widget.get_text()
                if text != self.get_history(x):
                    config.Prefs.run_dialog.history[x] = text

        # custom browser command
        widget = self.wtree.get_object('custom_browser_command')
        if widget:
            text = widget.get_text()
            if text:
                config.Prefs.globals.custom_browser_command = text

        # gui su client command
        widget = self.wtree.get_object('su_client')
        if widget:
            text = widget.get_text()
            if text:
                config.Prefs.globals.su = text


    def get_history(self, x):
        """ returns item x of the custom command history """
        history = config.Prefs.run_dialog.history
        while len(history) <= x:
            history.append('')
        return history[x]

    def get_color_spec(self, color):
        return '#%04x%04x%04x' % (color.red, color.green, color.blue)

    def build_archlist_widget(self):
        """ Create a table layout and populate it with 
            checkbox widgets representing the available
            keywords
        """
        debug.dprint("CONFIGDIALOG: build_archlist_widget()")

        # If frame has any children, remove them
        child = self.KeywordsFrame.get_child()
        if child != None:
            self.KeywordsFrame.remove(child)

        keywords = portage_lib.get_archlist()

        # Build table to hold radiobuttons
        size = len(keywords)
        maxcol = 3
        maxrow = size // maxcol - 1
        if maxrow < 1:
            maxrow = 1
        table = Gtk.Table(n_rows=int(maxrow), n_columns=int(maxcol-1), homogeneous=True)
        self.KeywordsFrame.add(table)
        self.kwList = []

        # Iterate through use flags collection, create
        # checkboxes and attach to table
        col = 0
        row = 0
        button_added = False
        clickable_button = False
        for keyword in keywords:
            button = Gtk.CheckButton(label=keyword)
            self.kwList.append([button, keyword])
            table.attach(button, col, col+1, row, row+1)
            button.show()
            button_added = True
            clickable_button = True
            button.set_active(keyword in config.Prefs.globals.archlist)
            # Increment col & row counters
            if button_added:
                col += 1
                if col > maxcol:
                    col = 0
                    row += 1
        if clickable_button:
            # Display the entire table
            table.show()
            self.KeywordsFrame.show()
            self.KeywordsFrame.set_sensitive(config.Prefs.globals.enable_archlist)
        else:
            self.KeywordsFrame.set_sensitive(False)
        debug.dprint("CONFIGDIALOG: build_archlist_widget(); widget build completed")

    def toggle_archlist(self, widget):
        """Toggles the archlist frame sensitivity
        """
        debug.dprint("CONFIGDIALOG: toggle_archlist(); signal caught")
        self.KeywordsFrame.set_sensitive(widget.get_active())
        config.Prefs.globals.enable_archlist = widget.get_active()

    def toggle_browser_table(self, widget):
        """Toggles custom browser command sensitivity
        """
        debug.dprint("CONFIGDIALOG: toggle_browser_table()")
        self.wtree.get_object('custom_browser_table').set_sensitive(widget.get_active())


