#!/usr/bin/env python3

"""
    ============
    | Terminal Notebook |
    -----------------------------------------------------------
    A graphical multipage notebook class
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
    
        from notebook import TerminalNotebook
"""

import time
from gettext import gettext as _

from gi.repository import Gdk, Gtk, Pango

from porthole import config
from porthole.terminal.constants import (
    BLOCK_SIZE,
    MAX_BLOCKS,
    PART_SIZE,
    SLIDER_CLOSE_ENOUGH,
    TAB_CAUTION,
    TAB_INFO,
    TAB_LABELS,
    TAB_PROCESS,
    TAB_QUEUE,
    TAB_WARNING,
    TABS,
)
from porthole.utils import debug


def set_view_style(view, fg=None, bg=None, font=None):
    """set the colors and font of a textview, None or '' = the default one"""
    if not hasattr(view, 'porthole_css'):
        view.porthole_css = Gtk.CssProvider()
        view.get_style_context().add_provider(view.porthole_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    css = ''
    for name, spec in (('color', fg), ('background-color', bg)):
        rgba = Gdk.RGBA()
        # parse it to not put anything that is not a color in the style sheet
        if spec and rgba.parse(spec):
            css += '%s: %s; ' % (name, rgba.to_string())
    view.porthole_css.load_from_data(('textview, textview text { %s}' % css).encode() if css else b'')
    view.modify_font(Pango.FontDescription.from_string(font) if font else None)


class TerminalNotebook:
    """generates a terminal notebook structure containing all needed views,
    buffers,handler id's, etc."""

    def __init__( self, notebook = None, wtree = None, set_statusbar = None): # all arrays follow the same TABS order
        self.notebook = notebook
        self.wtree = wtree
        self.set_statusbar = set_statusbar
        self.view = [] #[None, None, None, None]
        self.scrolled_window = [] #[None, None, None, None, None]
        self.view_buffer = [] #[None, None, None, None]
        self.view_buffer_types = {TAB_PROCESS:"log",
                                         TAB_WARNING:"warning",
                                         TAB_CAUTION:"caution",
                                         TAB_INFO:"summary",
                                         TAB_QUEUE:None}
        self.tab = [] #[None, None, None, None]
        self.visible_tablist = []
        self.tab_showing = [True, False, False, False, False] # initialize to default state
        self.current_tab = 0
        self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.vadjustment = [] #[None, None, None, None, None]
        self.last_scroll = [0] * len(TABS) # the last or highest values of them
        self.vhandler_id = [] #[None, None, None, None, None]
        self.auto_scroll = [True, False, False, False, False]
        self.end_mark = [] # hold the end of buffer text marks for autoscrolling
        self.last_text = [] # keep a record of the last text entered
        self.block_marks = [] # see reset_blocks()
        self.get_tab_list() # initialize to default state

        # save the tab contents and remove them until we need em
        self.process_tab = self.notebook.get_nth_page(TAB_PROCESS)
        self.warning_tab = self.notebook.get_nth_page(TAB_WARNING)
        self.caution_tab = self.notebook.get_nth_page(TAB_CAUTION)
        self.info_tab = self.notebook.get_nth_page(TAB_INFO)
        self.queue_tab = self.notebook.get_nth_page(TAB_QUEUE)
        # the pages in the order of the TABS
        self.pages = [self.process_tab, self.warning_tab, self.caution_tab, self.info_tab, self.queue_tab]
        self.notebook.remove_page(TAB_QUEUE)
        self.notebook.remove_page(TAB_INFO)
        self.notebook.remove_page(TAB_CAUTION)
        self.notebook.remove_page(TAB_WARNING)

        # get the buffer & view widgets and assign them to their arrays
        widget_labels = ["process_text", "warnings_text", "cautions_text", "info_text"]
        for x in widget_labels:
            buff = self.wtree.get_object(x).get_buffer()
            self.view_buffer += [buff]
            view = self.wtree.get_object(x)
            self.view += [view]
            self.last_text += ['\n']
        self.set_view_styles()
        widget_labels = ["scrolledwindow2", "scrolledwindow8", "scrolledwindow7",
                         "scrolledwindow5", "scrolledwindow4"]
        for x in widget_labels:
            window = self.wtree.get_object(x)
            self.scrolled_window += [window]

        # Catch button events on info, caution & warning tabs
        # Following a double click on a line, bring that line
        # in the process window into focus near center screen
        self.view[TAB_INFO].connect("button_press_event", self.button_event)
        self.view[TAB_CAUTION].connect("button_press_event", self.button_event)
        self.view[TAB_WARNING].connect("button_press_event", self.button_event)
        self.view[TAB_INFO].connect("button_release_event", self.button_event)
        self.view[TAB_CAUTION].connect("button_release_event", self.button_event)
        self.view[TAB_WARNING].connect("button_release_event", self.button_event)
        # Initialize event widget source
        self.event_src = None

        # Set formatting tags now that tabs are established
        self.current_tagnames = ['default']
        self.esc_tags = {}
        self.esc_seq_dict = {}
        self.set_tags()
        # text mark to mark the start of the current command
        self.command_start = None
        self.reset_blocks()

        debug.dprint("NOTEBOOK: get & connect to vadjustments")
        #debug.dprint(TABS[:-1])
        for x in TABS[:-1]:
            #debug.dprint(x)
            adj = self.scrolled_window[x].get_vadjustment()
            self.vadjustment +=  [adj]
            id = self.vadjustment[x].connect("value_changed", self.set_scroll, x)
            self.vhandler_id += [id]
            #self.auto_scroll[x] = False  # already initialized to True
            # create autoscroll end marks to seek to &
            end_mark = self.view_buffer[x].create_mark(("end_mark"+str(x)), self.view_buffer[x].get_end_iter(), False)
            self.end_mark += [end_mark]
        #debug.dprint("NOTEBOOK: __init__() -- self.vadjustment[]," +
        #       "self.vhandler_id[], self.autoscroll")
        #debug.dprint(self.vadjustment)
        #debug.dprint(self.vhandler_id)
        #debug.dprint(self.auto_scroll)
        self.notebook.connect("switch-page", self.switch_page)


    def set_view_styles(self):
        """set the colors and fonts of the textviews to the ones in the preferences"""
        for tab, view in enumerate(self.view):
            if tab == TAB_PROCESS or config.Prefs.terminal.all_tabs_use_custom_colors:
                fg, bg, weight = config.Prefs.TAG_DICT['default']
                set_view_style(view, fg, bg, config.Prefs.terminal.font)
            else:
                set_view_style(view)

    def get_tab_list(self):
        """creates the current notebook tab list"""
        #tabs_showing = 0
        self.visible_tablist = []
        tab_num = 0
        #debug.dprint("NOTEBOOK: get_tab_list -- self.tab_showing")
        #debug.dprint(self.tab_showing)
        for tab in self.tab_showing:
            #debug.dprint(tab_num)
            #debug.dprint(tab)
            if tab:
                self.visible_tablist += [tab_num]
            tab_num += 1
        debug.dprint("NOTEBOOK: get_tab_list() new self.visible_tablist: %s" % self.visible_tablist)
        return

    def get_current_vadjustment_value(self):
        """gets the value for the currently showing tab"""
        return self.vadjustment[self.current_tab].get_value()

    def show_tab(self, tab):
        """ Create the label for the tab and show it """
        if self.tab_showing[tab]:
            return
        # this hbox will hold the icon and label
        hbox = Gtk.Box()
        icon = Gtk.Image()
        # set the icon, label, tab, and position of the tab
        if tab == TAB_WARNING:
            icon.set_from_icon_name("dialog-warning", Gtk.IconSize.MENU)
            label, tab, pos = _(TAB_LABELS[TAB_WARNING]), self.warning_tab, 1
            self.tab_showing[TAB_WARNING] = True
        elif tab == TAB_CAUTION:
            icon.set_from_icon_name("dialog-warning", Gtk.IconSize.MENU)
            label, tab = _(TAB_LABELS[TAB_CAUTION]), self.caution_tab
            # quick hack to make it always show before info & queue tabs
            pos = self.notebook.page_num(self.info_tab)
            if pos == -1:
                pos = self.notebook.page_num(self.queue_tab)
                if pos == -1:
                    pos = 2
            self.tab_showing[TAB_CAUTION] = True
        elif tab == TAB_INFO:
            icon.set_from_icon_name("dialog-information", Gtk.IconSize.MENU)
            label, tab = _(TAB_LABELS[TAB_INFO]), self.info_tab
            pos = self.notebook.page_num(self.queue_tab)
            # set to show before queue tab
            if pos == -1: pos = 3
            self.tab_showing[TAB_INFO] = True
        elif tab == TAB_QUEUE:
            icon.set_from_icon_name("gtk-index", Gtk.IconSize.MENU)
            label, tab, pos = _(TAB_LABELS[TAB_QUEUE]), self.queue_tab, 4
            self.tab_showing[TAB_QUEUE] = True
        # pack the icon and label onto the hbox
        hbox.pack_start(icon, False, False, 0)
        hbox.pack_start(Gtk.Label(label=label), False, False, 0)
        hbox.show_all()
        # insert the tab
        self.notebook.insert_page(tab, hbox, pos)
        # reset the visible_tablist
        self.get_tab_list()
        debug.dprint("NOTEBOOK: self.visible_tablist %s" % self.visible_tablist)

    def hide_tab(self, tab):
        pos = -1
        if tab == TAB_WARNING:
            pos = self.notebook.page_num(self.warning_tab)
        elif tab == TAB_CAUTION:
            pos = self.notebook.page_num(self.caution_tab)
        elif tab == TAB_INFO:
            pos = self.notebook.page_num(self.info_tab)
        elif tab == TAB_QUEUE:
            pos = self.notebook.page_num(self.queue_tab)
        if pos != -1:
            debug.dprint("NOTEBOOK: hiding tab %s, pos %s." % (tab, pos))
            self.notebook.remove_page(pos)
            self.tab_showing[tab] = False
            self.get_tab_list()

    def copy_selected(self, *widget):
        """ Copy selected text to clipboard """
        if self.current_tab != TAB_QUEUE:
            self.view_buffer[self.current_tab].copy_clipboard(self.clipboard)

    def clear_buffers(self, *widget):
        """ Clear the text buffers """
        self.view_buffer[TAB_PROCESS].set_text('')
        self.view_buffer[TAB_WARNING].set_text('')
        self.view_buffer[TAB_CAUTION].set_text('')
        self.view_buffer[TAB_INFO].set_text('')
        self.view_buffer[TAB_PROCESS].set_modified(False)
        self.view_buffer[TAB_WARNING].set_modified(False)
        self.view_buffer[TAB_CAUTION].set_modified(False)
        self.view_buffer[TAB_INFO].set_modified(False)
        self.reset_blocks()

    def reset_blocks(self):
        """start to count the size of the text in the tabs again"""
        for buffer, marks in zip(self.view_buffer, self.block_marks, strict=False):
            for mark in marks:
                buffer.delete_mark(mark)
        # the size of the last block of text, and where the other ones end
        self.block_size = [0] * len(self.view_buffer)
        self.block_marks = [[] for buffer in self.view_buffer]
        # the number of lines that are not in the buffer anymore
        self.removed_lines = [0] * len(self.view_buffer)
        self.removed_time = 0

    def limit_size(self, num):
        """remove the oldest block of text if there are too many of them.
           It has to be called at the start of a line"""
        if self.block_size[num] < BLOCK_SIZE:
            return
        buffer = self.view_buffer[num]
        marks = self.block_marks[num]
        marks.append(buffer.create_mark(None, buffer.get_end_iter(), True))
        self.block_size[num] = 0
        if len(marks) < MAX_BLOCKS[num]:
            return
        debug.dprint("NOTEBOOK: limit_size(); removing the oldest text of tab %d" % num)
        mark = marks.pop(0)
        self.removed_time = time.monotonic()
        self.removed_lines[num] += buffer.get_iter_at_mark(mark).get_line()
        buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_mark(mark))
        buffer.delete_mark(mark)
        # it takes the place of one of the lines, or of the last one of these texts
        self.removed_lines[num] -= 1
        text = _("*** The first %d lines were removed, there is too much output\n") % (self.removed_lines[num] + 1)
        buffer.insert_with_tags_by_name(buffer.get_start_iter(), text, 'note')

    def format_line_number(self):
        """returns the number of the last line in the process tab, as it is shown"""
        return "%06d " % (self.removed_lines[TAB_PROCESS] + self.view_buffer[TAB_PROCESS].get_line_count())

    def button_event(self, widget, event):
        """ Catch button events.  When a dbl-click occurs save the widget
            as the source.  When a corresponding button release from the same
            widget occurs, move to the process window and jump to the line
            number clicked on.
        """
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            # Capture the source of the dbl-click event
            # but do nothing else
            self.event_src = widget

        elif event.type == Gdk.EventType.BUTTON_RELEASE and \
            self.event_src == widget:
            # clear the event source to prevent false restarts
            self.event_src = None
            # The button release event following the dbl-click
            # from the same widget, go ahead and process now
            # Convert x,y window coords to buffer coords and get line text
            x = int(event.x)
            y = int(event.y)
            bufcoords = widget.window_to_buffer_coords(Gtk.TextWindowType.TEXT,x,y)
            # Get the start and end of that line
            iStart = widget.get_iter_at_location(0, bufcoords[1])[1]
            iStart.set_line_offset(0)
            iEnd = iStart.copy()
            iEnd.forward_find_char(lambda char, data: not char.isdigit())
            try:
                # get line number from textbuffer (0 based)
                # we'll do this inside a try clause in case the user
                # clicks on a line without a number or anything else
                # goes wrong!
                line = max(int(iStart.get_text(iEnd)) - 1 - self.removed_lines[TAB_PROCESS], 0)
                # Get the iter based on the line number index
                iter = self.view_buffer[TAB_PROCESS].get_iter_at_line_index(line,0)
                # Scroll to the line, try to position mid-screen
                self.view[TAB_PROCESS].scroll_to_iter(iter, 0.0, True, 0, 0.5)
                # Turn off auto scroll
                self.auto_scroll[TAB_PROCESS] = False
                # Display the tab
                self.notebook.set_current_page(TAB_PROCESS)
            except ValueError:
                pass
        return False  # Always return false for proper handling

    def set_scroll(self, vadjustment, tab):
        """Sets autoscrolling on when moved to bottom of scrollbar, and off when moved up"""
        #debug.dprint("NOTEBOOK: set_scroll() -- vadjustment")
        # It takes some time to get to the bottom if there is a lot of new text, so
        # this does not have to be the bottom when nobody moved it. It also gets lower
        # when the oldest text is removed, and a bit when it is rounded.
        value = vadjustment.get_value()
        if self.is_at_bottom(tab):
            self.auto_scroll[tab] = True
        elif time.monotonic() > self.removed_time + 1:
            if value < self.last_scroll[tab] - 1:
                self.auto_scroll[tab] = False
            else:
                value = max(value, self.last_scroll[tab])
        self.last_scroll[tab] = value

    def is_at_bottom(self, tab):
        """returns True if the end of the tab is visible, or almost"""
        vadjustment = self.vadjustment[tab]
        page_size = vadjustment.get_page_size()
        return vadjustment.get_upper() - vadjustment.get_value() - page_size < SLIDER_CLOSE_ENOUGH * page_size

    def finish_scrolling(self):
        """go on to the bottom of the current tab if it did not get there,
           that happens when the last output was fast"""
        if self.current_tab != TAB_QUEUE and self.auto_scroll[self.current_tab] and not self.is_at_bottom(self.current_tab):
            self.scroll_current_view()

    def switch_page(self, notebook, page, page_num):
        """callback function changes the current_page setting in the term structure"""
        debug.dprint("NOTEBOOK: switch_page(); page_num = " + str(page_num))
        self.current_tab = self.pages.index(page)
        if self.auto_scroll[self.current_tab]:
            self.scroll_current_view()
        return

    def scroll_current_view(self):
        """scrolls the current_tab"""
        if self.current_tab != TAB_QUEUE:
            self.view[self.current_tab].scroll_mark_onscreen(self.end_mark[self.current_tab])

    def set_tags(self):
        """ set the text formatting tags from prefs object """
        # NOTE: for ease of maintenance, all tabs have every tag
        #       defined for use.  Currently the code determines
        #       when & where to use the tags
        for process_tab in [TAB_PROCESS, TAB_WARNING, TAB_CAUTION, TAB_INFO]:
            bounds = self.view_buffer[process_tab].get_bounds()
            self.view_buffer[process_tab].remove_all_tags(*bounds)
            for key in config.Prefs.TAG_DICT:
                text_tag = config.Prefs.TAG_DICT[key]
                argdict = {}
                if text_tag[0]:
                    argdict["foreground"] = text_tag[0]
                if text_tag[1]:
                    argdict["background"] = text_tag[1]
                if text_tag[2]:
                    argdict["weight"] = text_tag[2]
                if key == 'default':
                    argdict = {} # already set as default for textview
                tag_table = self.view_buffer[process_tab].get_tag_table()
                foundtag = tag_table.lookup(key)
                if foundtag:
                    tag_table.remove(foundtag)
                self.view_buffer[process_tab].create_tag(key, **argdict)
        # shell format codes. Values defined with other tags in prefs.
        self.esc_seq_dict = { \
            1  : 'bold',
            2  : 'light',
            22 : None,
            30 : 'fg_black',
            31 : 'fg_red',
            32 : 'fg_green',
            33 : 'fg_yellow',
            34 : 'fg_blue',
            35 : 'fg_magenta',
            36 : 'fg_cyan',
            37 : 'fg_white',
            38 : None,
            39 : None,
            40 : 'bg_black',
            41 : 'bg_red',
            42 : 'bg_green',
            43 : 'bg_yellow',
            44 : 'bg_blue',
            45 : 'bg_magenta',
            46 : 'bg_cyan',
            47 : 'bg_white',
            48 : None,
            49 : None,
        }

    def overwrite(self, num, text, tagname = None):
        """ Overwrite text to a text buffer.  Line numbering based on
            the process window line count is automatically added.
            BUT -- if multiple text buffers are going to be updated,
            always update the process buffer LAST to guarantee the
            line numbering is correct.
            Optionally, text formatting can be applied as well
        """
        if text == '':
            #debug.dprint("Notebook: overwrite() no text to overwrite... returning")
            return
        #debug.dprint("Notebook: overwrite() -- num= " + str(num) + "..." + text)
        #debug.dprint(self.current_tab)
        width = len(self.format_line_number())
        iter = self.view_buffer[num].get_end_iter()
        if iter.get_chars_in_line() >= width:
            iter.set_line_offset(width)
        else:
            debug.dprint("*** Notebook: overwrite: not enough chars in line... no linenumber???")
            iter.set_line_offset(0)
        end = iter.copy()
        end.forward_line()
        self.view_buffer[num].delete(iter, end)
        if tagname == None:
           self.view_buffer[num].insert_with_tags_by_name(iter, text, *self.current_tagnames)
        else:
           self.view_buffer[num].insert_with_tags_by_name(iter, text, tagname)

    def append(self, num, text, tagname = None):
        """ Append text to a text buffer.  Line numbering based on
            the process window line count is automatically added.
            BUT -- if multiple text buffers are going to be updated,
            always update the process buffer LAST to guarantee the
            line numbering is correct.
            Optionally, text formatting can be applied as well
        """
        #debug.dprint("Notebook: append() -- num= " + str(num) + "..." + text)
        #debug.dprint(self.current_tab)
        if self.last_text[num].endswith('\n'):
            self.limit_size(num)
            iter = self.view_buffer[num].get_end_iter()
            self.view_buffer[num].insert_with_tags_by_name(iter, self.format_line_number(), 'linenumber')
            self.block_size[num] += PART_SIZE
        else:
            iter = self.view_buffer[num].get_end_iter()
        self.block_size[num] += len(text.encode('utf-8', 'replace')) + PART_SIZE
        if tagname == None:
            #self.view_buffer[num].insert(iter, text)
            #debug.dprint("Notebook: append(): attempting to set text with tagnames " + str(self.current_tagnames))
            self.view_buffer[num].insert_with_tags_by_name(iter, text, *self.current_tagnames)
        else:
            self.view_buffer[num].insert_with_tags_by_name(iter, text, tagname)
        if self.auto_scroll[num] and num == self.current_tab:
            self.scroll_current_view()
        self.last_text[num] = text

    def append_all(self, text, all = False, tag = None):
        """ Append text to all buffers """
        # we need certain info in all tabs to know where
        # tab messages came from
        self.append(TAB_WARNING, text, tag)
        self.append(TAB_CAUTION, text, tag)
        self.append(TAB_INFO, text, tag)
        # NOTE: always write to the process_text buffer LAST to keep the
        # line numbers correct - see self.append above
        if all: # otherwise skip the process_text buffer
            self.append(TAB_PROCESS, text, tag)

    def parse_escape_sequence(self, sequence = "[39;49;00m"):
        """ Handles xterm escape sequences. This includes colour change requests,
        window title changes and cursor position requests
        """
        #debug.dprint("Notebook: parse_escape_sequence(): parsing '%s'" % sequence)
        if sequence.startswith("[") and sequence.endswith("m"):
            #and sequence != "[A[73G [34;01m": # <== right justify the" [OK]"
            terms = sequence[1:-1].split(";")
            while terms:
                try:
                    item = int(terms.pop(0) or 0)  # an empty one means 0
                except ValueError:
                    debug.dprint("Notebook: parse_escape_sequence(); failed to convert '%s' to an integer" % sequence)
                    return False
                if item == 0:  # reset
                    self.esc_tags = {}
                elif item in (1, 2, 22):
                    self.esc_tags['weight'] = self.esc_seq_dict[item]
                elif item in (38, 48):
                    # 256 or 24 bit colors, not supported. Skip the parameters
                    del terms[:2 if terms[:1] == ['5'] else 4]
                elif 30 <= item <= 39:
                    self.esc_tags['fg'] = self.esc_seq_dict[item]
                elif 40 <= item <= 49:
                    self.esc_tags['bg'] = self.esc_seq_dict[item]
                elif 90 <= item <= 97:  # bright colors
                    self.esc_tags['fg'] = self.esc_seq_dict[item - 60]
                elif 100 <= item <= 107:
                    self.esc_tags['bg'] = self.esc_seq_dict[item - 60]
                else:
                    debug.dprint("Notebook: parse_escape_sequence(): ignoring term '%s'" % item)
            self.current_tagnames = [self.esc_tags[key] for key in ('fg', 'bg', 'weight') if self.esc_tags.get(key)]
            if not self.current_tagnames:
                self.current_tagnames = ['default']
            #debug.dprint("Notebook: parse_escape_sequence(): tagnames are %s" % self.current_tagnames)
            return True
        elif sequence[:3] in ["]2;", "]0;", "]1;"]:
            # note: 2 = window title, 1 = icon name, 0 = window title and icon name
            # it ends with either a bell character or an escape and a backslash
            sequence = sequence[3:-1].rstrip(chr(27))
            self.set_statusbar(sequence)
            return True
        elif sequence.startswith("k") and sequence.endswith(chr(27) + "\\"):
            sequence = sequence[1:-2]
            self.set_statusbar(sequence)
            return True
        else:
            # note: the "[A" then "[-7G" used to display "[ ok ]" on the
            # right hand side of patching lines is currently unsupported.
            debug.dprint("Notebook: parse_escape_sequence(): unsupported escape sequence '%s'" % sequence)
            return False

    def set_startmark( self ):
        start_iter = self.view_buffer[TAB_PROCESS].get_end_iter()
        if self.command_start:
            # move the start mark
            self.view_buffer[TAB_PROCESS].move_mark_by_name("command_start",start_iter)
        else:
            # create the mark
            self.command_start = self.view_buffer[TAB_PROCESS].create_mark( \
                "command_start",start_iter, True)
