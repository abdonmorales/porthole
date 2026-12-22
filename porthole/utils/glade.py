#!/usr/bin/env python3

'''
    Porthole Utils Package
    Loads the windows and dialogs from the glade files

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor, Brian Dolbec,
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

import os
import xml.etree.ElementTree as ElementTree

import gi

gi.require_version('Gtk', '3.0')
from gi.repository import Gtk

from porthole import config


def glade_objects(filename, toplevel):
    """ return the ids of toplevel and of all the other root objects of the
        glade file that it uses, e.g. the images of its menu items """
    roots = {root.get('id'): root for root in ElementTree.parse(filename).getroot().iter('object')
             if root.get('id')}
    children = {child.get('id') for root in roots.values()
                for child in root.iterfind('.//child//object')}
    found = [toplevel]
    for name in found:  # found grows while looping over it
        for item in roots[name].iter('property'):
            if item.text in roots and item.text not in children and item.text not in found:
                found.append(item.text)
    return found


def load_glade(name, toplevel):
    """ return a Gtk.Builder with the toplevel widget from the glade file
        'glade/<name>' of the data directory """
    filename = os.path.join(config.Prefs.DATA_PATH, 'glade', name)
    wtree = Gtk.Builder()
    wtree.set_translation_domain(config.Prefs.APP)
    # the used objects have to be loaded before the ones that refer to them
    wtree.add_objects_from_file(filename, glade_objects(filename, toplevel)[::-1])
    return wtree
