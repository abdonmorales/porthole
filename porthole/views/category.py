#!/usr/bin/env python3

'''
    Porthole Views
    The view filter classes

    Copyright (C) 2003 - 2009 Fredrik Arnerup, Daniel G. Taylor, Brian Dolbec,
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
from gettext import gettext as _

from gi.repository import Gtk

from porthole.utils import debug
from porthole.views.commontreeview import CommonTreeView
from porthole.views.models import C_ITEM, CategoryModel


class CategoryView(CommonTreeView):
    """ Self contained treeview to hold categories """
    def __init__(self):
        """ Initialize """
        # initialize the treeview
        CommonTreeView.__init__(self)
        # setup the column
        self.cat_column = Gtk.TreeViewColumn(_("Categories"),
                                    Gtk.CellRendererText(),
                                    text = C_ITEM["short_name"])
        self.append_column(self.cat_column)
        self.cat_column.set_visible(True)
        self.cat_column.set_expand(True)
        self.count_column = Gtk.TreeViewColumn(_("# pkgs"),
                                    Gtk.CellRendererText(),
                                    text = C_ITEM["count"])
        self.append_column(self.count_column)
        self.count_column.set_visible(True)
        self.count_column.set_expand(False)
       # setup the model
        self.model = CategoryModel()
        self.set_model(self.model)
        # connect to clicked event
        self.last_category = None
        self.connect("cursor-changed", self._clicked)
        # register default callback
        self.register_callback()
        self.search_cat = False
        debug.dprint("VIEWS: Category view initialized")

    def set_search( self, option ):
        self.search_cat = option
        if option == True:
            self.cat_column.set_title(_("Search History"))
        elif option == False:
            self.cat_column.set_title(_("Categories"))


    def register_callback(self, category_changed = None):
        """ Register callbacks for events """
        self._category_changed = category_changed

    def _clicked(self, treeview, *args):
        """ Handle treeview clicks """
        model, iter = treeview.get_selection().get_selected()
        if iter: category = model.get_value(iter, C_ITEM["full_name"])
        else: category = self.last_category
        # has the selection really changed?
        if category != self.last_category:
            debug.dprint("VIEWS: category change detected")
            # then call the callback if it exists!
            if self._category_changed:
                self.last_category = category
                self._category_changed(category)
        # save current selection as last selected
        self.last_category = category

    def clear(self):
        """ Clear the category tree """
        self.last_category = None
        CommonTreeView.clear(self)

    def populate(self, categories, _sort = True, counts = None):
        """Fill the category tree."""
        self.clear()
        last_full_names = []
        if _sort:
            categories.sort()
        if self.search_cat == True:
            self.populate_search(categories, counts)
            return
        #set parent_iter to top level
        parent_iter = [None]
        for cat in categories:
            if cat: # != 'virtual':
                cat_split = cat.split("-")
                max_level = len(cat_split)-1
                for i in range(len(cat_split)):
                    # determine the full_name to this level, default to minimum first part of possible split
                    full_name = '-'.join(cat_split[:i+1] or cat_split[0])
                    if i < max_level:
                        # add parent/subparent row
                        len_full_names = len(last_full_names)
                        if len_full_names > i  and last_full_names[i] == full_name:
                            continue # skip to the next level
                        # delete any previous deeper levels
                        if i > 0:
                            parent_iter = parent_iter[:i+1]
                            last_full_names = last_full_names[:i]
                        else:
                            parent_iter = [None]
                            last_full_names = []
                        last_full_names.append(full_name)
                        parent_iter.append(self.model.insert_before(parent_iter[i], None))
                        self.model.set_value(parent_iter[i+1], C_ITEM["short_name"], cat_split[i])
                        self.model.set_value(parent_iter[i+1], C_ITEM["full_name"], None) #last_full_names[i]) # needed?
                        self.model.set_value( parent_iter[i+1], C_ITEM["count"], str(0) )
                    else:   # last one, short_name, i == max_level
                        # child row
                        parent_iter = parent_iter[:i+1]
                        last_full_names.append(full_name)
                        parent_iter.append(self.model.insert_before(parent_iter[i], None))
                        self.model.set_value(parent_iter[i+1], C_ITEM["short_name"], cat_split[i] )
                        self.model.set_value( parent_iter[i+1], C_ITEM["full_name"], full_name )
                        if counts != None: # and counts[cat] != 0:
                            self.model.set_value( parent_iter[i+1], C_ITEM["count"], str(counts[cat]) )
                            # update the parent counts
                            for iter in parent_iter[1:i+1]:
                                prev_count = self.model.get_value( iter, C_ITEM["count"] )
                                self.model.set_value( iter, C_ITEM["count"], str(counts[cat]+ int(prev_count)) )

    def populate_search( self, categories, counts ):
        debug.dprint("VIEWS: populating category view with search history")
        for string in categories:
            iter = self.model.insert_before(None, None)
            self.model.set_value( iter, C_ITEM["short_name"], string )
            self.model.set_value( iter, C_ITEM["full_name"], string )
            if counts != None: # and counts[string] != 0:
                self.model.set_value( iter, C_ITEM["count"], str(counts[string]) )
