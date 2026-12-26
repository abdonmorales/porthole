#!/usr/bin/env python3

"""
    ============
    | Terminal |
    -----------------------------------------------------------
    A graphical process output viewer/filter and emerge queue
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
    This program recognizes these run-time parameters:
        -d, --debug     Send debug messages to the screen
        -l, --local     Use the local path for data files (for cvs version)
        -v, --version   Print out the program version

    -------------------------------------------------------------------------
    To use this program as a module:
    
        from terminal import ProcessManager

        def callback():
            print "This is called when a process finishes"

        manager = ProcessManager(environment, preferences)
        manager.add(package_name, command_to_run, callback)
        ...
    -------------------------------------------------------------------------
    References & Notes
    
    1. Pygtk2 refs & tutorials - http://www.pygtk.org
    2. GTK2 text tags can use named colors (see /usr/X11R6/lib/X11/rgb.txt)
       or standard internet rgb values (e.g. #02FF80)
 
"""

# import external [system] modules
import datetime
import os
import re
import signal
import time
from gettext import gettext as _
from gettext import ngettext

from gi.repository import Gdk, GLib, Gtk

# import our modules
from porthole import backends, config
from porthole.dialogs.password import ask_password
from porthole.dialogs.simple import message_dialog
from porthole.readers.process_reader import PASSWORD_COMMAND, PASSWORD_PROMPT, ProcessOutputReader, spawn
from porthole.terminal.constants import (
    COMPLETED,
    FAILED,
    KILLED,
    KILLED_STRING,
    MAX_ESCAPE_SEQ,
    MAX_LINE,
    MAX_LINE_PARTS,
    TAB_CAUTION,
    TAB_INFO,
    TAB_PROCESS,
    TAB_QUEUE,
    TAB_WARNING,
    TERMINATED_STRING,
    TEXT_CHUNK,
    TIME_SLICE,
)
from porthole.terminal.fileselector import FileSel
from porthole.terminal.notebook import TerminalNotebook
from porthole.terminal.term_queue import TerminalQueue
from porthole.utils import debug
from porthole.utils.dispatcher import Dispatcher
from porthole.utils.glade import load_glade
from porthole.utils.utils import BadLogFile, environment, estimate, pretend_check

portage_lib = backends.portage_lib


class ProcessManager:
    """ Manages queued and running processes """
    def __init__(self, env = None, log_mode = False):
        """ Initialize """
        debug.dprint("TERMINAL: ProcessManager; process id = %d ****************" %os.getpid())
        if log_mode:
            self.title = "Porthole Log Viewer"
        else:
            self.title = "Porthole-Terminal"
            debug.dprint(self.title)
        self.log_mode = log_mode
        self.env = environment() if env is None else env
        # there is no window until it is needed
        self.window = None
        self.password = None
        # the process that got the password
        self.password_process = None
        self.killed = False
        self.Failed = False
        self.isPretend = False
        self.file_input = False
        self.callback_armed = False
        self.killed_id = None
        # the window is not visible until a process is added
        self.window_visible = False
        # called without arguments when the queue or its status has changed
        self.queue_changed = None
        self.task_completed = True
        self.confirm = False
        self.status_text = ''
        # filename and serial #
        self.directory = None
        self.filename = None
        self.untitled_serial = -1
        # there is a new log viewer for each log, so it can be destroyed when it is closed
        self.allow_delete = log_mode
        # create the process reader
        self.reader = ProcessOutputReader(Dispatcher(self.process_done))
        # Added a Line Feed check in order to bypass code if LF's are not used ==> CR only
        self.LF_check = True #False
        #self.cr_count = 0
        self.line_num = 0
        self.badpassword_check = False
        self.badpassword_linenum = 0


    def reset_buffer_update(self):
        # clear process output buffer
        self.process_buffer = ''
        self.line_buffer = ''
        # set some persistent variables for text capture
        self.catch_seq = False
        self.escape_seq = "" # to catch the escape sequence in
        self.first_cr = True  # first time cr is detected for a line
        self.overwrite_till_nl = False  # overwrite until after a '\n' detected for this line
        self.resume_line = None
        self.lastchar = ''
        self.cr_flag = False
        self.b_flag = False
        self.force_buffer_write = True
        self.pending_text = ''  # output that is not in the buffer yet
        self.line_parts = 0  # number of parts of the line with their own color

    def show_window(self):
        """ Show the process window """

        self.reset_buffer_update()

        if self.window:
            debug.dprint("TERMINAL: show_window(): window attribute already set... attempting show")
            # clear text buffer and emerge queue, hide tabs
            self.clear_buffer(None)
            debug.dprint("TERMINAL: show_window(): buffers cleared... clearing queue model...")
            if not self.process_queue.queue_paused:
                self.process_queue.clear()
            debug.dprint("TERMINAL: show_window(): queue model cleared")
            for tab in [TAB_WARNING, TAB_CAUTION, TAB_INFO]: #, TAB_QUEUE]:
                self.term.hide_tab(tab)
            self.term.last_text = ['\n'] * len(self.term.view) # re-set last-text
            self.term.set_view_styles()
            # re-set misc. stuff
            self.term.command_start = None
            # re-set text tags
            self.term.set_tags()
            # show window
            self.window.show()
            self.window_visible = True
            #GLib.timeout_add(100, self.update)
            debug.dprint("TERMINAL: show_window(): returning")
            return True
        self.create_window()
        self.window.show()

    def create_window(self):
        """ Create the process window with an empty queue, it is not visible yet """
        self.reset_buffer_update()
        # load the glade file
        self.wtree = load_glade("porthole.glade", "process_window")
        # these need to be before the callbacks
        # setup some aliases for easier access
        self.window = self.wtree.get_object("process_window")
        self.notebook = self.wtree.get_object("notebook1")
        self.minimized = False
        self.statusbar = self.wtree.get_object("statusbar")
        self.resume_menu = self.wtree.get_object("resume")
        self.skip_first_menu = self.wtree.get_object("skip_first1")
        self.save_menu = self.wtree.get_object("save1")
        self.save_as_menu = self.wtree.get_object("save_as")
        self.open_menu = self.wtree.get_object("open")
        # Initialize event widget source
        self.event_src = None
        # get a mostly blank structure to hold a number of widgets & settings
        self.term = TerminalNotebook(self.notebook, self.wtree, self.set_statusbar)
        # queue init
        self.process_queue = TerminalQueue(self._run, self.reader, self.wtree, self.term, self.set_resume)
        self.process_queue.changed_callback = self.queue_changed

        # setup the callbacks
        callbacks = {"on_process_window_destroy" : self.on_process_window_destroy,
                     "on_kill" : self.kill_process,
                     "on_resume_normal" : self.process_queue.resume,
                     "on_resume_skip_first" : self.process_queue.resume_skip_first,
                     "on_skip_queue" : self.process_queue.start,
                     "on_save_log" : self.do_save,
                     "on_save_log_as" : self.do_save_as,
                     "on_open_log" : self.do_open,
                     "on_copy" : self.term.copy_selected,
                     "on_clear" : self.clear_buffer,
                     "on_quit" : self.menu_quit,
                     "on_process_text_key_press_event" : self.on_pty_keypress,
                     "on_move_up" : self.process_queue.move_item_up,
                     "on_move_down" : self.process_queue.move_item_down,
                     "on_move_top": self.process_queue.move_item_top,
                     "on_move_bottom": self.process_queue.move_item_bottom,
                     "on_remove" : self.process_queue.remove_item,
                     "on_clear_queue": self.process_queue.clear,
                     "on_resume_queue_activate" : self.process_queue.restart,
                     "on_play_queue_button_clicked" : self.process_queue.restart,
                     "on_timer_button_clicked" : self.process_queue.timer,
                     "on_timer_activate" : self.process_queue.timer,
                     "on_pause_button_clicked" : self.process_queue.pause,
                     "on_pause_activate" : self.process_queue.pause
                     }
        self.wtree.connect_signals(callbacks)

        # used to skip a killed queue item if killed
        self.resume_available = False
        # translate the title
        self.title = _(self.title)
        # set the window title
        self.window.set_title(self.title)
        self.window.connect("window_state_event", self.new_window_state)
        # keep track of whether the window is visible, the queue timer can also show it
        self.window.connect("show", self.on_visibility_changed, True)
        self.window.connect("hide", self.on_visibility_changed, False)
        self.window.connect('delete-event', self.confirm_delete)

        # set keyboard focus to process tab
        self.wtree.get_object("process_text").grab_focus()
        # set the custom timer icon
        #self.wtree.get_object('timer_button_img').set_from_file(config.Prefs.DATA_PATH + "pixmaps/porthole-clock-20x20.png")
        # there is nothing to start in a log viewer
        for name in ('timer_button', 'timer'):
            self.wtree.get_object(name).set_sensitive(not self.log_mode)
        #self.wtree.get_object('timer_image').set_from_file(config.Prefs.DATA_PATH + "pixmaps/porthole-clock-20x20.png")
        # start the reader
        self.reader.start()
        GLib.timeout_add(100, self.update)

        if config.Prefs:
            self.window.resize((config.Prefs.emerge.verbose and
                                config.Prefs.terminal.width_verbose or
                                config.Prefs.terminal.width),
                                config.Prefs.terminal.height)
            # MUST! do this command last, or nothing else will _init__
            # after it until emerge is finished.
            # Also causes runaway recursion.
            # size_request signal removed in GTK 3; use configure-event instead
            self.window.connect("configure-event", self.on_size_request)

    def add( self, name, command, callback, sender = None ):
        if sender is None:
            sender = _('Non-DBus')
        # show the window if it isn't visible
        if not self.window_visible:
            self.show_window()
            # clear process list, too
            if self.reader.process_running:
                debug.dprint("*** TERM_QUEUE: add_process: There should be NO process running here!")
                debug.dprint("*** TERM_QUEUE: add_process: Dangerous things may happen after this point!")
            self.process_queue.new_window = True

        self.process_queue.add(name, command, callback, sender)

    def get_queue(self):
        """ returns the queue, also when no process was added to it yet """
        if not self.window:
            self.create_window()
        return self.process_queue

    def show_queue(self):
        """ Show the window with the queue """
        self.get_queue()
        self.window.present()
        self.notebook.set_current_page(self.notebook.page_num(self.term.queue_tab))

    def queue_status(self):
        """ returns a text that describes what the queue is doing """
        if not self.window:
            return _("The queue is empty.")
        queue = self.process_queue
        count = len(queue.pending_commands())
        if not count:
            text = _("The queue is empty.")
        else:
            text = ngettext("%d command is left in the queue.", "%d commands are left in the queue.", count) % count
        if queue.queue_paused:
            text += "\n" + _("It is paused.")
        if queue.queue_timer.is_set():
            text += "\n" + queue.queue_timer.describe()
        return text

    def on_visibility_changed(self, window, visible):
        self.window_visible = visible

    def on_size_request(self, window, gbox):
        """ Store new size in prefs """
        # get the width and height of the window
        width, height = window.get_size()
        # set the preferences
        if config.Prefs.emerge.verbose:
            config.Prefs.terminal.width_verbose = width
        else:
            config.Prefs.terminal.width = width
        config.Prefs.terminal.height = height

    def new_window_state(self, widget, event):
        """set the minimized variable to change the title to the same as the statusbar text"""
        #debug.dprint("TERMINAL: window state event: %s" % event.new_window_state) # debug print statements
        #debug.dprint(event.changed_mask
        state = event.new_window_state
        if state & Gdk.WindowState.ICONIFIED:
            #debug.dprint("TERMINAL: new_window_state; event = minimized")
            self.minimized = True
            self.window.set_title(self.status_text)
        elif self.minimized:
            #debug.dprint("TERMINAL: new_window_state; event = unminimized")
            self.minimized = False
            self.window.set_title(self.title)
        return False

    def _run(self, command_string, command_id):
        """ Run a given command string """
        debug.dprint("TERMINAL: running command string '%s'" % command_string)
        # we can't be killed anymore
        self.killed = False
        self.task_completed = False
        self.reset_buffer_update()
        self.command_id = command_id
        # reset back to terminal mode in case it is not
        self.log_mode = False
        self.warning_count = 0
        self.caution_count = 0
        self.Failed = False
        self.isPretend = pretend_check(command_string)
        self.term.set_startmark()
        # set the resume buttons to not be sensitive
        self.resume_menu.set_sensitive(False)
        self.save_menu.set_sensitive(False)
        self.save_as_menu.set_sensitive(False)
        self.open_menu.set_sensitive(False)
        # show a message that the process is starting
        self.term.append_all("*** " + command_string + " ***\n", True, 'command')
        self.set_statusbar("*** " + command_string + " ***")
        try:
            self.reader.start_process(*spawn(command_string, self.env))
        except OSError as e:
            self.term.append_all("*** %s ***\n" % e, True, 'error')
            self.Failed = True
            # do not call it now, since the queue is not done yet with starting it
            Dispatcher(self.process_done)()

    def menu_quit(self, widget):
        """ hide the window when the close button is pressed """
        debug.dprint("TERMINAL: menu_quit()")
        if self.confirm_delete():
            return
        debug.dprint("TERMINAL: menu==>quit clicked... starting destruction")
        self.window.destroy()

    def on_process_window_destroy(self, widget, data = None):
        """Window was closed"""
        debug.dprint("TERMINAL: on_process_window_destroy()")
        # kill any running processes
        self.kill_process()
        # stop the reader, this also closes the terminal of a running process
        self.reader.die = True
        self.reader.join()
        if self.reader.f:
            self.reader.f.close()
        self.task_completed = True
        self.password = None
        # the window is no longer showing
        self.window_visible = False
        self.wtree = None
        self.window = None

    def kill_process(self, widget = None, confirm = False):
        """ Kill currently running process """
        if not self.reader.process_running and not self.file_input:
            debug.dprint("TERMINAL: No running process to kill!")
            debug.dprint("TERMINAL: leaving kill_process")
            return True
        self.kill()
        if self.log_mode:
            debug.dprint("LOG: set statusbar -- log killed")
            self.set_statusbar(_("***Log Process Killed!"))
        else:
            self.was_killed()
        debug.dprint("TERMINAL: leaving kill_process")
        return True

    def kill(self):
        """Kill process."""
        if self.log_mode:
            # the reader stops when it notices this, and update() closes the file
            self.reader.file_input = False
            debug.dprint("LOG: leaving kill()")
            return True
        # If started and still running
        if self.reader.process_running:
            if not self.killed:
                self.reader.write("\x03")
                debug.dprint("TERMINAL: ctrl-C sent to process")
            else:
                # it did not stop after the ctrl-C
                try:
                    os.killpg(self.reader.process.pid, signal.SIGTERM)
                except OSError as e:  # it is gone, or it runs as another user
                    debug.dprint("TERMINAL: kill(), OSError %s" % e)
                    self.reader.write("\x03")
            self.killed = True
        debug.dprint("TERMINAL: leaving kill()")
        return True

    def was_killed(self):
        debug.dprint("TERMINAL: was_killed(); setting queue icon")
        # set the queue icon to killed
        self.killed_id = self.process_queue.set_process(KILLED)
        debug.dprint("TERMINAL: was_killed(); setting resume to sensitive")
        # set the resume buttons to sensitive
        self.set_resume(True)
        debug.dprint("TERMINAL: leaving was_killed()")


    def confirm_delete(self, widget = None, *event):
        if self.allow_delete:
            retval = False
        else:
            debug.dprint("TERMINAL: disallowing delete event")
            retval = True
        if not self.task_completed:
            err = _("Confirm: Kill the Running Process")
            result = message_dialog(self.window, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO, err)
            if result != Gtk.ResponseType.YES:
                debug.dprint("TERMINAL: confirm_delete(); stopping delete")
                return True
            debug.dprint("TERMINAL: confirm_delete(); confirmed")
            self.kill_process()
            if not self.process_queue.queue_paused:
                # the commands after it would not be started anymore
                self.process_queue.clear()
        # hide the window. if retval is false it'll be destroyed soon.
        self.window.hide()
        self.window_visible = False
        # ask for it again the next time
        self.password = None
        return retval

    def force_buffer_write_timer(self):
        """ Indicates that text in the buffer should be displayed immediately. """
        #debug.dprint("TERMINAL: force_buffer_write_timer(): setting True")
        self.force_buffer_write = True
        return False # don't repeat call

    def newline(self):
        #debug.dprint("TERMINAL: newline(); self.cr_count = %d, self.line_num = %d" %(self.cr_count, self.line_num))
        tag = None
        self.b_flag = False
        if self.line_buffer != self.process_buffer:
            overwrite = True
        else:
            overwrite = False
        # check for a failed password
        #debug.dprint("TERMINAL: newline(); self.line_num = %d, self.badpassword_linenum = %d, check = %s" \
        #                    %(self.line_num, self.badpassword_linenum,str(self.badpassword_check)))
        if self.badpassword_check and self.badpassword_linenum == self.line_num:
            debug.dprint("TERMINAL: newline(); checking for a bad password...")
            if  config.Config.isBadPassword(self.line_buffer):
                debug.dprint("TERMINAL: newline(); found a bad password...deleting bad password")
                #delete it so it gets a new one
                self.password = None
            # check is done reset to False
            self.badpassword_check = False
            debug.dprint("TERMINAL: newline(); bad password check complete...resetting bad_password_check = False")
        #if config.Config.isEmerge(self.process_buffer):
        elif config.Config.isEmerge(self.line_buffer):
            # add the pkg info to all other tabs to identify fom what
            # pkg messages came from but no need to show it if it isn't
            tag = 'emerge'
            self.term.append(TAB_INFO, self.line_buffer, tag)
            self.term.append(TAB_WARNING, self.line_buffer, tag)
            if not self.file_input:
                self.process_queue.merge_started = True
                self.set_file_name(self.line_buffer)
                self.set_statusbar(self.line_buffer[:-1])
                self.resume_line = self.line_buffer
                if self.callback_armed:
                    self.do_callback()
                    self.callback_armed = False

        elif config.Config.isAction(self.line_buffer):
            if not self.term.tab_showing[TAB_INFO]:
                self.term.show_tab(TAB_INFO)
                self.term.view_buffer[TAB_INFO].set_modified(True)
            tag = 'caution'
            self.term.append(TAB_INFO, self.line_buffer, tag)

        #elif config.Config.isInfo(self.process_buffer):
        elif config.Config.isInfo(self.line_buffer):
            # Info string has been found, show info tab if needed
            if not self.term.tab_showing[TAB_INFO]:
                self.term.show_tab(TAB_INFO)
                self.term.view_buffer[TAB_INFO].set_modified(True)

            # Check for fatal error
            #if config.Config.isError(self.process_buffer):
            if config.Config.isError(self.line_buffer):
                self.Failed = True
                tag = 'error'
                self.term.append(TAB_INFO, self.line_buffer, tag)
            else:
                tag = 'info'
                self.term.append(TAB_INFO, self.line_buffer)

            # Check if the info is ">>> category/package-version merged"
            # then set the callback to return the category/package to update the db
            #debug.dprint("TERMINAL: update(); checking info line: %s" %self.process_buffer)
            if (not self.file_input) and config.Config.isMerged(self.line_buffer):
                self.callback_armed = True
                debug.dprint("TERMINAL: update(); Detected sucessfull merge: " + self.line_buffer)
            #else:
                #debug.dprint("TERMINAL: update(); merge not detected")

        elif config.Config.isWarning(self.line_buffer):
            # warning string has been found, show info tab if needed
            if not self.term.tab_showing[TAB_WARNING]:
                self.term.show_tab(TAB_WARNING)
                self.term.view_buffer[TAB_WARNING].set_modified(True)
            # insert the line into the info text buffer
            tag = 'warning'
            self.term.append(TAB_WARNING, self.line_buffer)
            self.warning_count += 1

        elif config.Config.isCaution(self.line_buffer):
            # warning string has been found, show info tab if needed
            if not self.term.tab_showing[TAB_CAUTION]:
                self.term.show_tab(TAB_CAUTION)
                self.term.view_buffer[TAB_CAUTION].set_modified(True)
            # insert the line into the info text buffer
            tag = 'caution'
            self.term.append(TAB_CAUTION, self.line_buffer)
            self.caution_count += 1

        if self.overwrite_till_nl:
            #debug.dprint("TERMINAL: '\\n' detected in overwrite mode, calling overwrite()")
            self.term.overwrite(TAB_PROCESS, self.line_buffer[:-1], tag)
            self.term.append(TAB_PROCESS, '\n', tag)
            self.overwrite_till_nl = False
        elif overwrite and tag:
            #debug.dprint("TERMINAL: overwrite and tag = True, calling overwrite()")
            self.term.overwrite(TAB_PROCESS, self.line_buffer[:-1], tag)
            self.term.append(TAB_PROCESS, '\n', tag)
        else:
            self.term.append(TAB_PROCESS, self.process_buffer, tag)
        self.process_buffer = ''  # reset buffer
        self.line_buffer = ''
        self.line_parts = 0
        self.line_num += 1

    def break_line(self):
        """end a line that is so long that it would take minutes to show it"""
        self.process_buffer += '\n'
        self.line_buffer += '\n'
        self.newline()

    def output_waiting(self):
        """returns True if there is output that is not in the buffer yet"""
        return bool(self.pending_text or self.reader.string)

    def add_text(self, text):
        """ Add text to the buffer """
        for char in text:
            if char:
                ord_char = ord(char)
                #if ord_char <=31 or (ord_char >=127 and ord_char<=160):
                #    debug.dprint("TERMINAL: adding control char to buffer: %s" % (ord_char ))
                # if we find a CR without a LF, switch to overwrite mode
                if self.cr_flag:
                    # gcc and some emerge output no longer outputs a LF so addded a bypass switch
                    # no, seems gcc is sending 2 <cr>'s before a LF
                    if (self.LF_check and ord_char != 10): # or ord(self.lastchar) == 13:
                        #debug.dprint("TERMINAL: self.LF_check = True and the next char != 10, but = %d, self.cr_count = %d, self.lastchar = %d" %(ord_char, self.cr_count,ord(self.lastchar)))
                        tag = None
                        if self.first_cr:
                            #debug.dprint("TERMINAL: self.first_cr = True")
                            self.term.append(TAB_PROCESS, self.process_buffer, tag)
                            self.first_cr = False
                            #debug.dprint("TERMINAL: resetting self.first_cr to True, setting self.overwrite_till_nl = True")
                            self.overwrite_till_nl = True
                            self.process_buffer = ''
                            self.line_buffer = ''
                        # overwrite until after a '\n' detected for this line
                        else:
                            #debug.dprint("TERMINAL: self.first_cr = False, calling overwrite()")
                            self.term.overwrite(TAB_PROCESS, self.process_buffer, tag)
                            self.process_buffer = ''
                            self.line_buffer = ''
                        self.line_parts = 0
                    else:
                        # reset for next time
                        self.first_cr = True
                    self.cr_flag = False
                # catch portage escape sequences for colour and terminal title
                if self.catch_seq and (ord_char != 27 or self.escape_seq[:1] in (']', 'k')):
                    self.escape_seq += char
                    if len(self.escape_seq) > MAX_ESCAPE_SEQ:  # it has no end, do not wait for it
                        self.catch_seq = False
                        self.escape_seq = ''
                    elif self.escape_seq.startswith('['):
                        # xterm escape sequence. terminated with:
                        # @ (63), A to Z (64 to 90), a to z (97 to 122), {,|,},~ (123 to 126)
                        # and _perhaps_ '`' (96) (an erroneous character may be output to the
                        # screen after this)
                        # also note: this list may not be exhaustive......
                        if 63 <= ord_char <= 90 or 96 <= ord_char <= 126:
                            self.catch_seq = False
                            #debug.dprint('escape_seq = ' + self.escape_seq)
                            self.term.parse_escape_sequence(self.escape_seq)
                            self.escape_seq = ''
                    elif self.escape_seq.startswith(']'):
                        if ord_char == 7 or self.escape_seq.endswith('\x1b\\'):
                            self.catch_seq = False
                            self.term.parse_escape_sequence(self.escape_seq)
                            self.escape_seq = ''
                    elif self.escape_seq.startswith('k'): # note - terminated with chr(27) + \
                        if self.escape_seq.endswith('\x1b\\'): # \x1b = chr(27)
                            self.catch_seq = False
                            self.term.parse_escape_sequence(self.escape_seq)
                            self.escape_seq = ''
                    elif self.escape_seq in ('(', ')'):
                        pass # character set selection, has one more character
                    else: # don't know how to handle this - stop now
                        self.catch_seq = False
                        self.term.parse_escape_sequence(self.escape_seq)
                        self.escape_seq = ''
                elif ord_char == 27:
                    self.catch_seq = True
                    self.escape_seq = ''
                    self.term.append(TAB_PROCESS, self.process_buffer, None)
                    self.process_buffer = ''
                    self.line_parts += 1
                    if self.line_parts >= MAX_LINE_PARTS:
                        self.break_line()
                elif char == '\b' : # backspace
                    # this is used when portage prints ">>> Updating Portage Cache"
                    # it uses backspaces to update the number. So on each update
                    # we display the old value (better than waiting for \n)
                    # (it's also used for the spinner and some other stuff)
                    if self.lastchar != '\b': # i.e. starting to delete old value
                        if not self.b_flag: # initial display
                            self.term.append(TAB_PROCESS, self.line_buffer)
                        else: # every other display until \n is found
                            #debug.dprint("TERMINAL: self.b_flag = True, calling overwrite()")
                            self.term.overwrite(TAB_PROCESS, self.line_buffer)
                    #self.process_buffer = ''
                    self.line_buffer = self.line_buffer[:-1]
                    self.b_flag = True
                    #debug.dprint("TERMINAL: self.b_flag = True, setting self.overwrite_till_nl = True")
                    self.overwrite_till_nl = True
                elif ord_char == 13:  # carriage return
                    self.cr_flag = True
                    #self.cr_count += 1
                    #debug.dprint("TERMINAL: update(); <cr> detected, self.cr_count = %d, self.lastchar = %d" %(self.cr_count, ord(self.lastchar)))
                elif char.isprintable() or char in '\t\n': # no unprintable
                    self.process_buffer += char
                    self.line_buffer += char
                    if ord_char == 10: # newline
                        #debug.dprint("TERMINAL: update(); <LF> detected, self.cr_count = " + str(self.cr_count))
                        self.newline()
                    elif len(self.line_buffer) >= MAX_LINE:
                        self.break_line()
                    elif self.force_buffer_write:
                        if self.overwrite_till_nl:
                            # keep it, the next time the whole line is written again
                            self.term.overwrite(TAB_PROCESS, self.line_buffer)
                        else:
                            self.term.append(TAB_PROCESS, self.process_buffer)
                            self.process_buffer = ''
                        self.force_buffer_write = False
                        GLib.timeout_add(200, self.force_buffer_write_timer)
                self.lastchar = char

    def update(self):
        """ Get the new output, and add it to the buffer """
        if not self.window: # it was destroyed
            return False
        # check it before getting the string, to not miss the end of the file
        file_done = self.file_input and not self.reader.file_input
        if not self.pending_text:
            self.pending_text = self.reader.take_string()
        if not self.window_visible and not self.file_input:
            self.pending_text = ''
            return True
        text = self.pending_text
        # It depends on the output how long this takes. The window has to stay
        # usable, so leave the rest for the next time.
        end = time.monotonic() + TIME_SLICE
        while self.pending_text and time.monotonic() < end:
            chunk, self.pending_text = self.pending_text[:TEXT_CHUNK], self.pending_text[TEXT_CHUNK:]
            self.add_text(chunk)
        if self.pending_text:
            return True
        # maybe it is waiting for input
        if self.force_buffer_write and self.process_buffer:
            #debug.dprint("TERMINAL: update(): nothing else to do - forcing text to buffer")
            if self.overwrite_till_nl:
                #self.term.overwrite(TAB_PROCESS, self.line_buffer)
                #self.line_buffer = ''
                pass
            else:
                self.term.append(TAB_PROCESS, self.process_buffer)
                self.process_buffer = ''
            self.force_buffer_write = False
            GLib.timeout_add(200, self.force_buffer_write_timer)
        #debug.dprint("TERMINAL: update() checking file input/reader finished")
        if file_done and not self.output_waiting(): # reading file finished
            debug.dprint("LOG: update()... end of file input... cleaning up")
            self.term.append(TAB_PROCESS, self.process_buffer)
            self.reset_buffer_update()
            self.finish_update()
            self.term.view_buffer[TAB_PROCESS].set_modified(False)
            self.set_statusbar(_("*** Log loading complete : %s") % self.filename)
            self.reader.f.close()
            self.file_input = False
        if not text:
            self.term.finish_scrolling()
            # perhaps sudo is waiting for a password
            if self.password_needed():
                self.do_password_popup()
        return True

    def password_needed(self):
        """returns True if the current line is a password prompt from
        a command that runs other commands as a different user"""
        return (self.reader.process_running and not self.killed
                and PASSWORD_PROMPT.match(self.line_buffer) is not None
                and PASSWORD_COMMAND.search(self.process_queue.get_command()) is not None
                and self.reader.waiting_for_password())

    def do_password_popup(self):
        """ Pops up a dialog asking for the users password """
        # show the prompt, and forget it to not ask twice
        if self.overwrite_till_nl:
            self.term.overwrite(TAB_PROCESS, self.line_buffer)
        else:
            self.term.append(TAB_PROCESS, self.process_buffer)
        self.process_buffer = ''
        self.line_buffer = ''
        if self.password_process is self.reader.process:
            # it asks again, so the password was wrong
            self.password = None
        if self.password is not None: # have already entered password, forward it
            debug.dprint("TERMINAL: do_password_popup: forwarding previously-entered password to sudo")
            self.forward_password()
            return
        debug.dprint("TERMINAL: do_password_popup: asking for user's password")
        process = self.reader.process
        password = ask_password(self.process_queue.get_command(), self.window)
        if not self.window or not self.reader.process_running or self.reader.process is not process:
            debug.dprint("TERMINAL: do_password_popup: too late, the process has finished")
        elif password is None:
            self.kill_process()
            self.term.append(TAB_PROCESS, '^C')
            # reset resume to false since emerge had not been called yet
            self.set_resume(False)
        elif not self.reader.waiting_for_password():
            # the command went on without it, another program would get the password
            debug.dprint("TERMINAL: do_password_popup: the process does not wait for the password anymore")
        else:
            self.password = password
            self.forward_password()

    def forward_password(self):
        """ Callback to pass a password to the terminal process """
        if self.reader.write(self.password + '\n'):
            self.password_process = self.reader.process
            self.term.append(TAB_PROCESS, '********')
            # set flag to watch for a bad password string
            self.badpassword_check = True
            self.badpassword_linenum = self.line_num + 1
            debug.dprint(" * TERMINAL: forward_password(): setting badpassword_check = True")
        else:
            debug.dprint("TERMINAL: forward_password(): Error forwarding password!")

    def on_pty_keypress(self, widget, event):
        """Catch keypresses in the terminal process window, and forward
        them on to the emerge process.
        """
        if not self.reader.process_running or not event.string:
            return
        self.reader.write(event.string)
        if event.string == "\003":
            debug.dprint("TERMINAL: on_pty_keypress(): cntl-c detected")
            # set the resume sensitive & set the queue icon to killed
            self.killed = True
            self.was_killed()

    def set_file_name(self, line):
        """extracts the ebuild name and assigns it to self.filename"""
        # e.g. ">>> Emerging (1 of 2) sys-libs/zlib-1.3::gentoo"
        match = re.search(r"/([^\s/:]+)", line)
        if match:
            self.filename = match.group(1) + "." + self.term.view_buffer_types[TAB_PROCESS]
            debug.dprint("TERMINAL: New ebuild detected, new filename: " + self.filename)

    def set_statusbar(self, string):
        """Update the statusbar without having to use push and pop."""
        self.statusbar.pop(0)
        self.statusbar.push(0, string)
        self.status_text = string
        if self.minimized:
            self.window.set_title(string)

    def finish_update(self):
        if self.warning_count != 0:
            self.term.append(TAB_INFO, _("*** Total warnings count for merge = %d \n")\
                        %self.warning_count, 'note')
            if not self.term.tab_showing[TAB_INFO]:
                self.term.show_tab(TAB_INFO)
                self.term.view_buffer[TAB_INFO].set_modified(True)
        if self.caution_count != 0:
            self.term.append(TAB_INFO, _("*** Total cautions count for merge = %d \n")\
                        %self.caution_count, 'note')
            if not self.term.tab_showing[TAB_INFO]:
                self.term.show_tab(TAB_INFO)
                self.term.view_buffer[TAB_INFO].set_modified(True)
        return

    def process_done(self, *args):
        """ Remove the finished process from the queue, and
        start the next one if there are any more to be run"""
        if not self.window:
            return
        # get the last of the output
        self.update()
        if self.output_waiting():
            GLib.timeout_add(100, self.wait_for_output)
            return
        if self.reader.exit_status:
            self.Failed = True
            if self.password_process is self.reader.process and not self.reader.finished_tools:
                # The tool did not start the command. The password must be wrong, do not
                # use it for the next command too, that could lock the user's account.
                self.password = None
        self.task_completed = True
        # if the last process was killed, stop until the user does something
        if self.killed:
            # display message that process has been killed
            killed_string = _(KILLED_STRING)
            self.term.append_all(killed_string,True)
            self.set_statusbar(killed_string[:-1])
            self.reset_buffer_update()
            self.process_queue.done(KILLED)
            debug.dprint("TERMINAL: process_done; self.killed = True, returning")
            return

        # If the user did an emerge --pretend, we print out
        # estimated build times on the output window
        if self.isPretend:
            self.estimate_build_time()
        self.finish_update()
        # display message that process finished
        terminaled_string = _(TERMINATED_STRING)
        self.term.append_all(terminaled_string,True)
        self.set_statusbar(terminaled_string[:-1])
        self.do_callback()
        self.callback_armed = False
        # set queue icon according to success or failure
        if self.Failed:
            self.process_queue.done(FAILED)
        else:
            self.process_queue.done(COMPLETED)

    def wait_for_output(self):
        """call process_done() again when update() has added all the output"""
        if self.window and self.output_waiting():
            return True
        self.process_done()
        return False

    def do_callback(self):
        # try to get a callback
        callback = self.process_queue.get_callback()
        # if there is a callback set, call it
        if callback:
            debug.dprint("TERMINAL: do_callback(); Calling callback()")
            callback()
            # callback(self.callback_package)

    def extract_num(self, line):
        """extracts the number of packages from the 'emerge (x of y) cat/package
        for setting the resume menu entries"""
        match = re.search(r"\((\d{1,9}) of (\d{1,9})\)", line)
        return int(match.group(2)) - int(match.group(1)) if match else 0

    def set_resume(self, active):
        """sets the resume menu to the desired state,
        checking and setting the individual entries to their correct state
        at the time """
        if active:
            if self.resume_line:
                remaining = self.extract_num(self.resume_line)
            else:
                remaining = 0

            if remaining:  # > 0
                self.skip_first_menu.set_sensitive(True)
            else:
                self.skip_first_menu.set_sensitive(False)
            self.resume_menu.set_sensitive(True)
            self.process_queue.set_menu_state()
        else:
            self.resume_menu.set_sensitive(False)

    def estimate_build_time(self):
        """Estimates build times based on emerge --pretend output"""
        start_iter = self.term.view_buffer[TAB_PROCESS].get_iter_at_mark(self.term.command_start)
        output = self.term.view_buffer[TAB_PROCESS].get_text(start_iter,
                                 self.term.view_buffer[TAB_PROCESS].get_end_iter(), False)
        package_list = []
        total = datetime.timedelta()
        for line in output.split("\n"):
            if config.Config.ebuild_re.match(line):
                match = re.search(r"\]\s+\S+/(\S+)", line)
                if match:
                    # We want to get rid of the version number in the package name
                    # because if a user is upgrading from, for instance, mozilla 1.4 to
                    # 1.5, there's a good chance the build times will be pretty close.
                    # So, we want to match only on the name
                    package_list.append(re.sub(r"-\d.*", "", match.group(1)))
        if len(package_list) > 0:
            estimates = {}  # it takes long to read the log file, do it once for each package
            for package in package_list:
                try:
                    if package not in estimates:
                        estimates[package] = estimate(package)
                    curr_estimate = estimates[package]
                except BadLogFile as e:
                    debug.dprint("TERMINAL: estimate_build_time(); %s" % e)
                    return None
                if curr_estimate is not None:
                    total += curr_estimate
                else:
                    self.term.append(TAB_PROCESS, _(
                            "*** Unfortunately, you don't have enough " \
                            "logged information about the listed packages " \
                            "to calculate estimated build times " \
                            "accurately.\n"), 'note')
                    return None
            hours, seconds = divmod(total.seconds, 3600)
            self.term.append(TAB_PROCESS, _(
                        "*** Based on the build history of these packages " \
                        "on your system, I can estimate that emerging them " \
                        "usually takes, on average, " \
                        "%(days)d days, %(hours)d hrs, %(minutes)d mins, and %(seconds)d secs.\n") %
                        {'days': total.days, 'hours': hours,
                         'minutes': seconds // 60, 'seconds': seconds % 60}, 'note')
            self.term.append(TAB_PROCESS, _(
                        "*** Note: If you have a lot of programs running on " \
                        "your system while porthole is emerging packages, " \
                        "or if you have changed your hardware since the " \
                        "last time you built some of these packages, this " \
                        "estimate may be inaccurate.\n"), 'note')

    def set_save_buffer(self):
        """Sets the save info for the notebook tab's visible buffer"""
        debug.dprint("TERMINAL: Entering set_save_buffer")
        # the queue has no text to save, use the output of its commands
        self.buffer_num = self.term.current_tab if self.term.current_tab != TAB_QUEUE else TAB_PROCESS
        self.buffer_to_save = self.term.view_buffer[self.buffer_num]
        self.buffer_type = self.term.view_buffer_types[self.buffer_num]
        debug.dprint("TERMINAL: set_save_buffer: " + str(self.buffer_num) + " type: " + self.buffer_type)
        return (self.buffer_num != None)

    def open_ok_func(self, filename):
        """callback function from file selector"""
        debug.dprint("LOG: Entering callback open_ok_func")
        # set terminal to log mode if not already
        self.log_mode = True
        if not self.window_visible: self.show_window()
        if not self.fill_buffer(filename):
            self.set_statusbar(_("*** Unknown File Loading error"))
            return False
        else:
            self.filename = filename
            self.set_statusbar(_("*** File Loading... Processing..."))
            return True

    def do_open(self, widget):
        """opens the file selector for file to open"""
        debug.dprint("LOG: Entering do_open")
        if not self.directory:
            self.set_directory()
        FileSel(self.title + _(": Open log File")).run(self.window or config.Mainwindow,
                                                       self.directory,
                                                       self.open_ok_func,
                                                       Gtk.FileChooserAction.OPEN, "*.log")
        debug.dprint("LOG: leaving do_open")

    def do_save_as(self, widget):
        """determine buffer to save as and saves it"""
        debug.dprint("LOG: Entering do_save_as")
        if not self.directory:
            self.set_directory()
        if self.set_save_buffer():
            self.check_buffer_saved(self.buffer_to_save, False)
        else:
            debug.dprint("TERMINAL: Error: buffer is already saved")

    def do_save(self, widget):
        """determine buffer to save and proceed"""
        debug.dprint("LOG: Entering do_save")
        if not self.directory:
            self.set_directory()
        if not self.filename:
            self.do_save_as(widget)
        else:
            if self.set_save_buffer():
                self.check_buffer_saved(self.buffer_to_save, True)
            else:
                debug.dprint("LOG: set_save_buffer error")

    def save_as_buffer(self):
        debug.dprint("LOG: Entering save_as_buffer")
        return FileSel(self.title + ": Save File").run(self.window,
                                                           self.filename,
                                                           self.save_as_ok_func)

    def save_as_ok_func(self, filename):
        """file selector callback function"""
        debug.dprint("LOG: Entering save_as_ok_func")
        old_filename = self.filename

        if (not self.filename or filename != self.filename):
            if os.path.exists(filename):
                err = _("Ovewrite existing file '%s'?")  % filename
                result = message_dialog(self.window, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO, err)
                if result != Gtk.ResponseType.YES:
                    return False

        self.filename = filename

        if self.save_buffer():
            return True
        else:
            self.filename = old_filename
            return False

    def set_directory(self):
        """sets the starting directory for file selection"""
        if not self.directory:
            # no directory was specified, so we are making one up
            debug.dprint("LOG: directory not specified, setting to default: %s" %config.Prefs.LOG_FILE_DIR)
            self.directory = config.Prefs.LOG_FILE_DIR

    def pretty_name(self):
        """pre-assigns generic filename & serial #"""
        debug.dprint("LOG: Entering pretty_name")
        if not self.directory: # just in case it is not set
            self.set_directory()
        # check if filename set and set the extension to the correct buffer type
        if self.filename:
            filename = os.path.splitext(self.filename)[0] + "." + self.buffer_type
            # save it where the logs are, unless the user selected another directory
            return os.path.join(self.directory, filename)
        else: # Untitlted filename
            while True: # find the next available filename
                self.untitled_serial = max(self.untitled_serial, 0) + 1
                filename = os.path.join(self.directory, "Untitled-%d.%s" % (self.untitled_serial, self.buffer_type))
                if not os.path.exists(filename):
                    return filename

    def fill_buffer(self, filename):
        """loads a file into the reader.string"""
        debug.dprint("LOG: Entering fill_buffer")
        try:
            f = open(filename, encoding='utf-8', errors='replace')
        except OSError as e:
            err = _("Cannot open file '%(filename)s': %(errmsg)s") % {"filename": filename, "errmsg": e.strerror}
            message_dialog(self.window, Gtk.MessageType.INFO, Gtk.ButtonsType.OK, err)
            return False
        self.clear_buffer(None)
        self.reset_buffer_update()
        self.warning_count = 0
        self.caution_count = 0
        self.set_statusbar(_("*** Loading File : %s") % filename)
        self.file_input = True
        self.reader.start_file(f)
        return True

    def save_buffer(self):
        """save the contents of the buffer"""
        debug.dprint("LOG: Entering save_buffer")
        if not self.filename:
            return False

        bak_filename = self.filename + "~"
        have_backup = False
        try:
            os.rename(self.filename, bak_filename)
            have_backup = True
        except FileNotFoundError:
            pass
        except OSError as e:
            d = {"filename" : self.filename, "bak_filename" : bak_filename, "errmsg" : e.strerror}
            err = _("Cannot back up '%(filename)s' to '%(bak_filename)s': %(errmsg)s") % d
            message_dialog(self.window, Gtk.MessageType.INFO, Gtk.ButtonsType.OK, err)
            return False

        self.set_statusbar(_("*** saving file: %s") % self.filename)
        start, end = self.buffer_to_save.get_bounds()
        text = self.buffer_to_save.get_text(start, end, False)
        if self.buffer_num == TAB_PROCESS:
            # strip the line numbers
            text = re.sub(r"^\d{6,} ", "", text, flags=re.MULTILINE)
        try:
            # "x": the old file was renamed, do not follow a link that somebody
            # else puts there
            with open(self.filename, "x", encoding='utf-8') as file:
                file.write(text)
        except OSError as e:
            err = _("Error writing to '%s': %s") % (self.filename, e.strerror)
            message_dialog(self.window, Gtk.MessageType.INFO, Gtk.ButtonsType.OK, err)
            if have_backup:
                try:
                    os.rename(bak_filename, self.filename)
                except OSError as e:
                    d = {"filename" : self.filename, "bak_filename" : bak_filename, "errmsg" : e.strerror}
                    err = _("Can't restore backup file '%(filename)s' to '%(bak_filename)s': %(errmsg)s\nBackup left as '%(bak_filename)s'") % d
                    message_dialog(self.window, Gtk.MessageType.INFO, Gtk.ButtonsType.OK, err)
            return False

        self.buffer_to_save.set_modified(False)
        self.set_statusbar(_("*** File saved : %s") % self.filename)
        debug.dprint("LOG: Buffer saved, exiting")
        return True

    def check_buffer_saved(self, _buffer, save = False):
        """checks if buffer has been modified before saving again"""
        debug.dprint("LOG: Entering check_buffer_saved")
        self.filename = self.pretty_name()
        cancel = [("gtk-cancel", Gtk.ResponseType.CANCEL)]
        if _buffer.get_modified():
            if save:
                msg = _("Save log to '%s'?") % self.filename
                result = message_dialog(self.window, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO, msg, cancel)
                if result == Gtk.ResponseType.YES:
                    return self.save_buffer()
                elif result == Gtk.ResponseType.NO:
                    return self.save_as_buffer()
                return False
            return self.save_as_buffer()
        msg = _("Buffer already saved &/or has not been modified: Proceed?")
        result = message_dialog(self.window, Gtk.MessageType.QUESTION, Gtk.ButtonsType.YES_NO, msg, cancel)
        if result == Gtk.ResponseType.YES:
            return self.save_as_buffer()
        return False

    def clear_buffer( self, *widget ):
        self.term.clear_buffers()
        self.filename = None
