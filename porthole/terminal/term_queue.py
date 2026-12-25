#!/usr/bin/env python3

"""
    ============
    | Terminal Queue |
    -----------------------------------------------------------
    A graphical process queue
    -----------------------------------------------------------
    Copyright (C) 2003 - 2009 Fredrik Arnerup, Brian Dolbec, 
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
    
        from term_queue import TerminalQueue

        def callback():
            print "This is called when a process finishes"

        my_queue = TerminalQueue(glade_tree, terminal_notebook)
        my_queue.add_process(package_name, command_to_run, callback)
        ...
    -------------------------------------------------------------------------
    References & Notes
    
    1. Pygtk2 refs & tutorials - http://www.pygtk.org
    2. GTK2 text tags can use named colors (see /usr/X11R6/lib/X11/rgb.txt)
        or standard internet rgb values (e.g. #02FF80)
    
"""

# import external [system] modules
from gettext import gettext as _

from gi.repository import Gdk, GdkPixbuf, GObject, Gtk

from porthole import config
from porthole.dialogs.simple import SingleButtonDialog, message_dialog
from porthole.dialogs.timer import ask_times
from porthole.terminal.constants import (
    COMPLETED,
    EXECUTE,
    FAILED,
    KILLED,
    PAUSED,
    PENDING,
    TAB_QUEUE,
)
from porthole.terminal.queue_timer import QueueTimer
from porthole.utils import debug
from porthole.utils.utils import get_treeview_selection, resume_command


class QueueModel(Gtk.ListStore):
    def __init__(self):
        Gtk.ListStore.__init__(self, GdkPixbuf.Pixbuf,            # hold the status icon
                                        GObject.TYPE_STRING,         # package name/ command name
                                        GObject.TYPE_STRING,         # command
                                        GObject.TYPE_INT,                # entry id
                                        GObject.TYPE_STRING,        # sender
                                        GObject.TYPE_BOOLEAN,    # killed
                                        GObject.TYPE_PYOBJECT,   # callback function
                                        GObject.TYPE_BOOLEAN,    # completed
                                        GObject.TYPE_INT                # killed_id
                                        )
        self.column = {'icon': 0,
                                'name':  1,
                                'command': 2,
                                'id': 3,
                                'sender': 4,
                                'killed': 5,
                                'callback': 6,
                                'completed': 7,
                                'killed_id': 8
                                }

    def set_data(self, iter, data):
        """set the values from data, a dictionary with the names of the columns as keys"""
        for name, value in data.items():
            self.set_value(iter, self.column[name], value)


class TerminalQueue:
    """A QUEUE queue"""
    def __init__(self, run_function = None, reader = None, wtree = None, term = None, set_resume = None):
        self._run = run_function
        self.reader = reader
        self.wtree = wtree
        self.term = term
        self.set_resume = set_resume
        self.window = wtree.get_object("process_window")
        self.queue_tree = wtree.get_object("queue_treeview")
        self.queue_menu = wtree.get_object("queue1")
        self.resume_menu = self.wtree.get_object("resume")
        self.skip_first_menu = self.wtree.get_object("skip_first1")
        self.skip_queue_menu = self.wtree.get_object("skip_queue")
        self.qmenu_items = { "move_top" : self.wtree.get_object("move_top"),
                                            "move_up": self.wtree.get_object("move_up1"),
                                            "move_down" : self.wtree.get_object("move_down1"),
                                            "move_bottom": self.wtree.get_object("move_bottom"),
                                            "queue_remove": self.wtree.get_object("remove1"),
                                            "clear_queue" : self.wtree.get_object("clear_queue")
                                            }
        # manually assin the keys array since .keys() may not return them in the correct order
        self.qmenu_keys = ["move_top","move_up", "move_down", "move_bottom", "queue_remove", "clear_queue"]
        self.save_menu = self.wtree.get_object("save1")
        self.save_as_menu = self.wtree.get_object("save_as")
        self.open_menu = self.wtree.get_object("open")
        self.play_btn = self.wtree.get_object("play_queue_button")
        self.play_menu = self.wtree.get_object("resume_queue")
        self.pause_btn = self.wtree.get_object("pause_button")
        self.pause_menu = self.wtree.get_object("pause")
        self.timer_btn = self.wtree.get_object("timer_button")
        # called without arguments when the queue or its status has changed
        self.changed_callback = None
        self.queue_timer = QueueTimer(self.timer_start, self.timer_pause)
        #debug.dprint("TERM_QUEUE: Attempting to change the pause, paly button image colors")
        """ Set up different colors for the pause & play buttons depending on it's state
            Gtk.StateType.NORMAL	State during normal operation.
            Gtk.StateType.ACTIVE	State of a currently active widget, such as a depressed button.
            Gtk.StateType.PRELIGHT	State indicating that the mouse pointer is over the widget and the widget will respond to mouse clicks.
            Gtk.StateType.SELECTED	State of a selected item, such the selected row in a list.
            Gtk.StateType.INSENSITIVE	State indicating that the widget is unresponsive to user actions.
        """
        for btn, state, color_str in [
            (self.pause_btn, Gtk.StateType.INSENSITIVE, "#962A1C"),
            (self.pause_btn, Gtk.StateType.NORMAL, "#DA311B"),
            (self.pause_btn, Gtk.StateType.PRELIGHT, "#F65540"),
            (self.play_btn, Gtk.StateType.INSENSITIVE, "#3C6E38"),
            (self.play_btn, Gtk.StateType.NORMAL, "#4EBA44"),
            (self.play_btn, Gtk.StateType.PRELIGHT, "#58F64A"),
        ]:
            btn.modify_fg(state, Gdk.color_parse(color_str))
        # initialize the model
        self.queue_model = QueueModel()
        # initialize some variables
        self.task_completed = True
        self.queue_paused = False
        self.killed_id = None
        self.start_when_done = False
        # True if the user has killed the last process that was started
        self.was_killed = False
        # the last process that was started
        self.process_iter = None
        # True if it is an emerge that has started to merge packages
        self.merge_started = False
        self.clear()
        # catch clicks to the queue tree
        self.queue_tree.connect("cursor-changed", self.clicked)
        # setup the queue treeview
        column = Gtk.TreeViewColumn(_("id"))
        text = Gtk.CellRendererText()
        column.pack_start(text, expand = True)
        column.add_attribute(text, "text",self.queue_model.column['id'])
        self.queue_tree.append_column(column)
        column = Gtk.TreeViewColumn(_("Packages to be merged      "))
        pixbuf = Gtk.CellRendererPixbuf()
        column.pack_start(pixbuf, expand = False)
        column.add_attribute(pixbuf, "pixbuf", self.queue_model.column['icon'])
        text = Gtk.CellRendererText()
        column.pack_start(text, expand = False)
        column.add_attribute(text, "text", self.queue_model.column['name'])
        self.queue_tree.append_column(column)
        column = Gtk.TreeViewColumn(_("Command"))
        text = Gtk.CellRendererText()
        column.pack_start(text, expand = True)
        column.add_attribute(text, "text", self.queue_model.column['command'])
        self.queue_tree.append_column(column)
        column = Gtk.TreeViewColumn(_("Sender"))
        text = Gtk.CellRendererText()
        column.pack_start(text, expand = True)
        column.add_attribute(text, "text", self.queue_model.column['sender'])
        self.queue_tree.append_column(column)
        self.queue_tree.set_model(self.queue_model)
        self.new_window = False
        # set the buttons and menu options sensitive state
        self.set_btn_menus()
        self.show_queue()

    def add(self, package_name, command_string, callback, sender):
        """ Add a process to the queue """
        debug.dprint("TERM_QUEUE: add(): command = " + str(command_string))
        self.new_window = False
        skip_first = False
        restart = False
        # if the last process was killed, check if it's the same thing
        if self.killed_id:
            debug.dprint("TERM_QUEUE: add(): self.killed is true")
            if package_name == self.get_name() and command_string == self.get_command():
                debug.dprint("TERM_QUEUE: add(): showing resume dialog")
                # The process has been killed, so help the user out a bit
                message = _("The package you selected is already in the emerge queue,\n" \
                            "but it has been killed. Would you like to resume the emerge?")
                result = self.resume_dialog(message)
                if result == Gtk.ResponseType.YES: # Resume
                    self.change_to_resume()
                elif result != Gtk.ResponseType.ACCEPT: # Cancel
                    return False
                restart = True
            else: # skip the killed process
                skip_first = True
            self.cleanup()

        if not restart:
            # check if the package is already in the emerge queue
            search_iter = self.process_iter
            if search_iter is None or self.get_completed() or skip_first:
                search_iter = self.next_iter()
            while search_iter:
                if (package_name == self.queue_model.get_value(search_iter, self.queue_model.column['name'])
                        and command_string == self.queue_model.get_value(search_iter, self.queue_model.column['command'])):
                    debug.dprint("TERM_QUEUE: add(): repeat command match")
                    # Let the user know it's already in the list
                    message = _("The package you selected is already in the emerge queue!")
                    SingleButtonDialog(_("Error Adding Package To Queue!"), self.window,
                                        message, None, _("OK"))
                    return False
                search_iter = self.queue_model.iter_next(search_iter)
            # add to the queue tab
            insert_iter = self.queue_model.append()
            self.queue_model.set_data(insert_iter, {'name': str(package_name), 'command': str(command_string),
                                                    'sender': str(sender), 'callback': callback, 'completed': False})
            self.refresh()
        # show the queue tab!
        self.show_queue()
        self.qmenu_items["clear_queue"].set_sensitive(True)
        # if no process is running, let's start one!
        self.start(skip_first)
        return True

    def cleanup( self ):
        """clean up a killed process in order to continue in the queue without resuming"""
        debug.dprint("TERM_QUEUE: cleanup(); cleaning up killed process")
        self.killed_id = None
        self.set_resume(False)

    def show_queue(self):
        #if not self.term.tab_showing[TAB_QUEUE]:
        self.term.show_tab(TAB_QUEUE)
        self.queue_menu.set_sensitive(True)

    def next_iter(self):
        """returns the iter of the first process that was not started yet, or None"""
        if self.process_iter is None:
            return self.queue_model.get_iter_first()
        return self.queue_model.iter_next(self.process_iter)

    def refresh(self):
        """update everything that depends on the position of the items in the queue"""
        for number, row in enumerate(self.queue_model, 1):
            row[self.queue_model.column['id']] = number
        self.process_id = self.get_id()
        self.next_id = len(self.queue_model) + 1
        # only the first pending process gets an icon while the queue is paused
        icon = self.render_icon("gtk-media-pause") if self.queue_paused else None
        pending = self.next_iter()
        while pending:
            self.queue_model.set_value(pending, self.queue_model.column['icon'], icon)
            icon = None
            pending = self.queue_model.iter_next(pending)
        self.set_menu_state()
        self.clicked()
        self.changed()

    def changed(self):
        """the queue or its status has changed, tell it to the main window"""
        self.timer_btn.set_tooltip_text(self.queue_timer.describe()
                                        or _("Set the times to start and to pause the queue"))
        if self.changed_callback:
            self.changed_callback()

    def pending_commands(self):
        """returns the commands that did not finish yet, including the running one but
           not one that the user has killed, a list of dictionaries"""
        columns = self.queue_model.column
        iter = self.next_iter()
        if self.process_iter and not self.get_completed() and not self.killed_id:
            iter = self.process_iter
        commands = []
        while iter:
            commands.append({key: self.queue_model.get_value(iter, columns[key]) for key in ("name", "command", "sender")})
            iter = self.queue_model.iter_next(iter)
        return commands

    def restart(self, *widget):
        """re-start the queue"""
        debug.dprint("TERM_QUEUE: restart()")
        self.queue_timer.start_at = None  # it is not needed anymore
        self.queue_paused = False
        self.set_btn_menus()
        self.refresh()
        if self.task_completed:
            debug.dprint("TERM_QUEUE: restart(); task is completed, calling start()")
            self.start(self.killed_id is not None)

    # skip_first needs to be true for the menu callback
    def start(self, skip_first = True):
        """runs the next process in the queue, or the one that was killed again
        unless skip_first is true.
        returns True if all completed, False if pending commands"""
        debug.dprint("TERM_QUEUE: start(%s)" %str(skip_first))
        if self.queue_paused:
            debug.dprint("TERM_QUEUE: start(); queue paused... returning")
            return False
        if self.reader.process_running or not self.task_completed:
            # done() starts the next one, but not if it was killed. If the user has
            # decided to continue since then, it has to do that anyway.
            self.start_when_done = self.was_killed
            self.skip_when_done = skip_first
            return False
        self.start_when_done = False
        if self.process_iter and not self.get_completed() and not skip_first:
            next_iter = self.process_iter
        else:
            next_iter = self.next_iter()
        self.cleanup()
        if next_iter:
            self.process_iter = next_iter
            self.run_process()
            return False
        debug.dprint("TERM_QUEUE: start(): all processes finished!")
        # re-activate the open/save menu items
        self.save_menu.set_sensitive(True)
        self.save_as_menu.set_sensitive(True)
        self.open_menu.set_sensitive(True)
        return True

    def run_process(self):
        """run the process at process_iter"""
        command = self.get_command()
        self.refresh()
        debug.dprint("TERM_QUEUE: There are pending processes, running now..id = " + str(self.process_id) + ". [" + command + "]" )
        self.task_completed = False
        self.merge_started = False
        self.was_killed = False
        self.set_process(EXECUTE)
        self._run(command, self.process_id)

    def pause(self, *widget):
        """pauses the queue"""
        if self.queue_paused:
            debug.dprint("TERM_QUEUE: pause(); queue already paused")
            return True
        self.queue_timer.pause_at = None  # it is not needed anymore
        self.queue_paused = True
        self.set_btn_menus()
        self.refresh()
        debug.dprint("TERM_QUEUE: pause(); queue paused... returning")
        return True

    def timer(self, *widget, parent=None):
        """let the user set the times to start and to pause the queue"""
        if not ask_times(parent or self.window, self.queue_timer):
            return
        if self.queue_timer.start_at:
            # wait until then, pause() would forget the time to pause it again
            self.queue_paused = True
            self.set_btn_menus()
        self.refresh()

    def timer_start(self):
        """it is time to start the queue"""
        if self.next_iter() or not self.task_completed:
            self.window.present()
        self.restart()

    def timer_pause(self):
        """it is time to pause the queue"""
        self.pause()
        self.changed()

    def get_path(self, iter):
        """returns the position of iter in the queue"""
        return self.queue_model.get_path(iter)[0]

    def selected_pending(self):
        """returns the iter of the selected item if it was not started yet, or else None"""
        selected_iter = get_treeview_selection(self.queue_tree)
        first = self.next_iter()
        if selected_iter and first and self.get_path(selected_iter) >= self.get_path(first):
            return selected_iter
        return None

    def items_switch(self, direction):
        """ Switch two adjacent queue items;
            direction is either 1 [down] or -1 [up] """
        debug.dprint("TERM_QUEUE: Switching queue items.")
        selected_iter = self.selected_pending()
        if selected_iter:
            path = self.get_path(selected_iter) + direction
            # only move up if it's not the first pending entry,
            # only move down if it's not the last entry
            if self.get_path(self.next_iter()) <= path < len(self.queue_model):
                self.queue_model.swap(selected_iter, self.queue_model.get_iter(path))
        # We're done, reset queue moves
        self.refresh()

    def move_item_up(self, widget):
        """ Move selected queue item up in the queue """
        self.items_switch(-1)

    def move_item_down(self, widget):
        """ Move selected queue item down in the queue """
        self.items_switch(1)

    def move_item_top(self, widget):
        """ Move selected queue item before the other pending ones, pauses the queue """
        debug.dprint("TERM_QUEUE: move_item_top()")
        self.pause()
        selected_iter = self.selected_pending()
        if selected_iter:
            first = self.next_iter()
            if self.get_path(selected_iter) != self.get_path(first):
                self.queue_model.move_before(selected_iter, first)
        self.refresh()

    def move_item_bottom(self, widget):
        """ Move selected queue item to the end of the queue, pauses the queue """
        debug.dprint("TERM_QUEUE: move_item_bottom()")
        self.pause()
        selected_iter = self.selected_pending()
        if selected_iter:
            self.queue_model.move_before(selected_iter, None)  # None = the end
        self.refresh()

    def remove_item(self, widget):
        """ Remove the selected item from the queue """
        selected_iter = get_treeview_selection(self.queue_tree)
        if not selected_iter:
            return
        path = self.get_path(selected_iter)
        if self.process_iter and path == self.get_path(self.process_iter):
            if self.reader.process_running or not self.task_completed:
                return
            # continue after the one before it
            self.process_iter = self.queue_model.get_iter(path - 1) if path > 0 else None
            self.cleanup()
        self.queue_model.remove(selected_iter)
        self.refresh()

    def clicked(self, *widget):
        """Handle clicks to the queue treeview"""
        selected_iter = get_treeview_selection(self.queue_tree)
        if not selected_iter:
            debug.dprint("TERM_QUEUE: clicked(); there is nothing selected.")
            self.set_queue_moves([False, False, False, False, False])
            return False
        id = self.queue_model.get_value(selected_iter, self.queue_model.column['id'])
        if id <= self.process_id:
            # if the item is already run don't make the move controls sensitive
            can_remove = id != self.process_id or self.task_completed
            self.set_queue_moves([False, False, False, False, can_remove])
            return True
        # if we reach here it's still needs to be processed
        # set the correct directions sensitive
        # shouldn't be able to move the top item up, etc...
        up = id > self.process_id + 1
        down = id < self.next_id - 1
        self.set_queue_moves([up, up, down, down, True])
        return True

    def clear( self, *widget ):
        """clear the queue, only the current process stays in it if it has not finished"""
        debug.dprint("TERM_QUEUE: clear();")
        if self.task_completed:
            self.process_iter = None
            self.killed_id = None
            self.queue_model.clear()
        else:
            for iter in [row.iter for row in self.queue_model]:
                if self.queue_model.get_value(iter, self.queue_model.column['id']) != self.process_id:
                    self.queue_model.remove(iter)
        self.refresh()
        self.qmenu_items["clear_queue"].set_sensitive(False)

    def set_queue_moves(self, state):
        for x, sensitive in enumerate(state):
            self.qmenu_items[self.qmenu_keys[x]].set_sensitive(sensitive)

    def set_icon( self, action_type):
        """set the icon of the current process"""
        icon = {KILLED: "gtk-cancel",
                FAILED: "gtk-stop",
                COMPLETED: "gtk-apply",
                EXECUTE: "gtk-execute",
                PAUSED: "gtk-media-pause",
                PENDING: None}[action_type]
        if self.process_iter:
            self.queue_model.set_value(self.process_iter, self.queue_model.column['icon'],
                                       self.render_icon(icon) if icon else None)

    def render_icon(self, icon):
        """ Render an icon for the queue tree """
        return self.queue_tree.render_icon(icon,
                    size = Gtk.IconSize.MENU, detail = None)

    def set_process( self, action_type):
        """set the state of the current process"""
        if action_type == KILLED:
            self.killed_id = self.process_id
            self.was_killed = True
        elif action_type in [COMPLETED, FAILED]:
            self.set_completed(True)
        self.set_icon(action_type)
        self.changed()
        return self.process_id

    def done( self, result):
        """the current process has finished, start the next one unless it was killed"""
        debug.dprint("TERM_QUEUE: done(); result = " + str(result))
        self.set_process(result)
        self.task_completed = True
        if result != KILLED:
            self.start(False)
        elif self.start_when_done:
            self.start(self.skip_when_done)
        self.clicked()

    def get_callback( self ):
        if self.process_iter:
            return self.queue_model.get_value(self.process_iter, self.queue_model.column['callback'])
        else:
            return None

    def get_command( self ):
        if self.process_iter:
            return self.queue_model.get_value(self.process_iter, self.queue_model.column['command'])
        else:
            return ""

    def get_name( self ):
        if self.process_iter:
            return self.queue_model.get_value(self.process_iter, self.queue_model.column['name'])
        else:
            return ""

    def get_id ( self ):
        if self.process_iter:
            return self.queue_model.get_value(self.process_iter, self.queue_model.column['id'])
        else:
            return 0

    def get_sender( self ):
        if self.process_iter:
            return self.queue_model.get_value(self.process_iter, self.queue_model.column['sender'])
        else:
            return ""

    def get_completed( self ):
        if self.process_iter:
            return self.queue_model.get_value(self.process_iter, self.queue_model.column['completed'])
        else:
            return True

    def set_completed( self, state ):
        """set the queue model completed state (boolean)
            returns a success boolean (optional)"""
        if self.process_iter:
            self.queue_model.set_value(self.process_iter, self.queue_model.column['completed'], state)
            return True
        else:
            return False

    def set_menu_state( self ):
        self.skip_queue_menu.set_sensitive(self.next_iter() is not None)

    def change_to_resume(self, options=''):
        """change the command of the current process to resume what it was doing"""
        # emerge saves its list of packages when it starts to merge them. Before
        # that it would resume an older list, so run the same command again.
        if self.merge_started:
            self.queue_model.set_value(self.process_iter, self.queue_model.column['command'],
                                       resume_command(self.get_command(), options))

    def resume( self, *widget):
        """ Resume killed process """
        # add resume to the command only if the killed process was not removed from the queue
        if self.killed_id:
            self.change_to_resume()
        self.start(False)

    def resume_skip_first(self, widget):
        """ Resume killed process, skipping first package """
        if self.killed_id:
            self.change_to_resume(config.Prefs.commands.options("skipfirst").rstrip())
        self.start(False)

    def set_btn_menus( self ):
        """sets the menu and buttons according to the paused state"""
        active = self.queue_paused
        self.play_menu.set_sensitive(active)
        self.play_btn.set_sensitive(active)
        self.pause_menu.set_sensitive(not active)
        self.pause_btn.set_sensitive(not active)

    def resume_dialog(self, message):
        """ Handle response when user tries to re-add killed process to queue """
        window = self.wtree.get_object("process_window")
        return message_dialog(window, Gtk.MessageType.QUESTION, Gtk.ButtonsType.CANCEL, message,
                              [(_("Execute"), Gtk.ResponseType.ACCEPT), (_("Resume"), Gtk.ResponseType.YES)])
