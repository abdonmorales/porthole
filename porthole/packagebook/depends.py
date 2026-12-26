#!/usr/bin/env python3

'''
    Porthole Depends TreeModel
    Calculates and stores package dependency information

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor,
    Brian Dolbec, Tommy Iorns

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

gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Gtk', '3.0')
from gettext import gettext as _

from gi.repository import GdkPixbuf, GObject, Gtk

from porthole import db
from porthole.backends import portage_lib
from porthole.backends.utilities import get_reduced_flags, slot_split, use_required_split
from porthole.utils import debug


class DependAtom:
    """Dependency Atom Class.
    Important methods: __repr__(), __eq__(), is_satisfied().
    """
    def __init__(self, parent):
        self.type = ''
        self.children = []
        self.parent = parent
        self.useflag = ''
        self.name = ''
        self.slot = ''
        self.required_use = ''
        self.complete = False

    def __repr__(self): # called by the "print" function
        """Returns a human-readable string representation of the DependAtom
        (used by the "print" statement)."""
        if self.type == 'DEP':
            return self.get_depname() + self.get_required_use()
        elif self.type == 'BLOCKER':
            return '!' + self.get_depname() + self.get_required_use()
        elif self.type == 'OPTION': prefix = '||'
        elif self.type == 'GROUP': prefix = ''
        elif self.type == 'USING': prefix = self.useflag + '?'
        elif self.type == 'NOTUSING': prefix = '!' + self.useflag + '?'
        elif self.type == 'REVISIONABLE':
            return '~' + self.get_depname() + self.get_required_use()
        else: return ''
        if self.children:
            bulk = ', '.join([kid.__repr__() for kid in self.children])
            return ''.join([prefix,'[',bulk,']'])
        elif prefix: return ''.join([prefix,'[]'])
        else: return ''

    def __eq__(self, test_atom): # "atomA == atomB" <==> "atomA.__eq__(atomB)"
        """Returns True if the test_atom is equivalent to self
        (used by the statement "atomA == atomB")"""
        if (not isinstance(test_atom, DependAtom)
                or self.type != test_atom.type
                or self.name != test_atom.name
                or self.slot != test_atom.slot
                or self.useflag != test_atom.useflag
                or self.required_use != test_atom.required_use
                or self.children != test_atom.children): # children will recurse
            return False
        else: return True

    __hash__ = None

    def get_dep(self):
        """Returns the dependency as portage needs it, without the '!' of blockers"""
        prefix = '~' if self.type == 'REVISIONABLE' else ''
        return prefix + self.get_depname() + self.get_required_use()

    def is_satisfied(self, use_flags):
        """Currently returns an object of variable type, indicating whether
        this dependency is satisfied.
        Returns -1 if being satisfied is irrelevant (e.g. use flag for a
        "USING" DependAtom is not set). Otherwise, the return value can be
        evaluated as True if the dep is satisfied, False if unsatisfied."""
        if self.type in ('DEP', 'REVISIONABLE'): # nonempty if is satisfied
            return portage_lib.get_installed_dep(self.get_dep(), use_flags)
        elif self.type == 'BLOCKER':
            return not portage_lib.get_installed_dep(self.get_dep(), use_flags)
        elif self.type == 'OPTION': # nonempty if any child is satisfied
            results = [child.is_satisfied(use_flags) for child in self.children]
            relevant = [a for a in results if a != -1]
            return [a for a in relevant if a] if relevant else -1
        elif self.type == 'GROUP': # 0 if not satisfied, 1 if satisfied
            satisfied = 1
            for child in self.children:
                if not child.is_satisfied(use_flags): satisfied = 0
            return satisfied
        elif self.type == 'USING': # -1 if not using, 0 if not satisfied, 1 if satisfied
            if self.useflag in use_flags:
                satisfied = 1
                for child in self.children:
                    if not child.is_satisfied(use_flags): satisfied = 0
            else: satisfied = -1
            return satisfied
        elif self.type == 'NOTUSING': # -1 if using, 0 if not satisfied, 1 if satisfied
            if self.useflag not in use_flags:
                satisfied = 1
                for child in self.children:
                    if not child.is_satisfied(use_flags): satisfied = 0
            else: satisfied = -1
            return satisfied
    def get_depname(self):
        if self.slot == '':
            return self.name
        else:
            return self.name + ':' + self.slot

    def get_required_use(self):
        if self.required_use == '':
            return ''
        else:
            return "[" + self.required_use +"]"

class DependsTree(Gtk.TreeStore):
    """Calculate and display dependencies in a treeview"""
    def __init__(self):
        """Initialize the TreeStore object"""
        Gtk.TreeStore.__init__(self, GObject.TYPE_STRING,   # depend name
                                GdkPixbuf.Pixbuf,                      # icon to display
                                GObject.TYPE_PYOBJECT,   # package object
                                GObject.TYPE_BOOLEAN,    # is_satisfied
                                GObject.TYPE_STRING,        # package name
                                GObject.TYPE_STRING,        # installed version
                                GObject.TYPE_STRING,        # latest recommended version
                                GObject.TYPE_STRING,       # keyword
                                GObject.TYPE_STRING,        # use flags required to be enabled
                                GObject.TYPE_PYOBJECT)   # (package, ebuild, depth) of dependencies to load
        self.column = {
            "depend" : 0,
            "icon" : 1,
            "package" : 2,
            "satisfied" : 3,
            "name" : 4,
            "installed" : 5,
            "latest" : 6,
            "keyword":7,
            "required_use":8,
            "pending":9
        }
        self.dep_depth = 0
        self.parent_use_flags = {}

    def add_atomized_depends_to_tree(self, atomized_depends_list, depends_view,
                                     parent_iter=None, add_satisfied=1, ebuild = None, is_new_child = False):
        """Add atomized dependencies to the tree"""
        if ebuild and is_new_child:
            self.parent_use_flags[self.dep_depth] = get_reduced_flags(ebuild)
        elif is_new_child:
            self.parent_use_flags[self.dep_depth] = portage_lib.settings.SystemUseFlags
        for atom in atomized_depends_list:
            satisfied = atom.is_satisfied(self.parent_use_flags[self.dep_depth])
            if satisfied:
                icon = "gtk-yes"
                add_kids = 0
            else:
                icon = "gtk-no"
                add_kids = 1

            if add_satisfied or not satisfied: # then add deps to treeview
                iter = self.insert_before(parent_iter, None)
                if atom.type == 'USING':
                    text = _("Using %s") % atom.useflag
                    if satisfied == -1: icon = "gtk-remove" # -1 ==> irrelevant
                    add_kids = -1 # add kids but don't expand unsatisfied deps
                    add_satisfied = 1
                elif atom.type == 'NOTUSING':
                    text = _("Not Using %s") % atom.useflag
                    if satisfied == -1: icon = "gtk-remove" # -1 ==> irrelevant
                    add_kids = -1 # add kids but don't expand unsatisfied deps
                    add_satisfied = 1
                elif atom.type =='DEP':
                    text = atom.get_depname()
                    if not satisfied and self.dep_depth < 4:
                        add_kids = 1
                elif atom.type == 'BLOCKER':
                    text = "!" + atom.get_depname()
                    if not satisfied: icon = "gtk-dialog-warning"
                elif atom.type == 'OPTION':
                    text = _("Any of:")
                    add_kids = -1 # add kids but don't expand unsatisfied deps
                    add_satisfied = 1
                elif atom.type == 'GROUP':
                    text = _("All of:")
                    add_kids = -1 # add kids but don't expand unsatisfied deps
                    add_satisfied = 1
                elif atom.type =='REVISIONABLE':
                    text = '~' + atom.get_depname()
                    if not satisfied and self.dep_depth < 4:
                        add_kids = 1

                if icon:
                    self.set_value(iter, self.column["icon"], depends_view.render_icon_pixbuf(icon,
                                      Gtk.IconSize.MENU))
                self.set_value(iter, self.column["depend"], text)
                self.set_value(iter, self.column["satisfied"], bool(satisfied))
                self.set_value(iter, self.column["required_use"], atom.get_required_use())
                if atom.type in ['DEP', 'BLOCKER', 'REVISIONABLE']:
                    depname = portage_lib.get_full_name(atom.name)
                    if not depname:
                        debug.dprint(" * DependsTree: add_atomized_depends_list(): No depname found for '%s'" % atom.name)
                        continue
                    pack = db.db.get_package(depname)
                    self.set_value(iter, self.column["package"], pack)
                # add kids if we should
                if add_kids < 0 and add_satisfied != -1:
                    self.add_atomized_depends_to_tree(atom.children, depends_view, iter, add_kids)
                elif (atom.type in ["DEP", "REVISIONABLE"] and pack and add_kids > 0
                        and not satisfied and self.dep_depth <= 4):
                    # be carefull of depth
                    best,keyworded,masked  = portage_lib.get_dep_ebuild(atom.get_dep())
                    # get the least unstable dep_ebuild that satisfies the dep
                    if best != '':
                        dep_ebuild = best
                    elif keyworded != '':
                        dep_ebuild = keyworded
                    else:
                        dep_ebuild = masked
                    if dep_ebuild and get_depends(pack, dep_ebuild):
                        # The number of rows would grow exponentially with the depth,
                        # so load them when the user expands this one.
                        self.set_value(iter, self.column["pending"], (pack, dep_ebuild, self.dep_depth + 1))
                        self.insert_before(iter, None) # to get an expander

    def load_children(self, depends_view, iter):
        """Add the dependencies of a row that is expanded for the first time,
           returns True if there were any to load"""
        pending = self.get_value(iter, self.column["pending"])
        if not pending:
            return False
        self.set_value(iter, self.column["pending"], None)
        placeholder = self.iter_children(iter)
        package, ebuild, self.dep_depth = pending
        try:
            self.add_atomized_depends_to_tree(atomize_depends_list(get_depends(package, ebuild)) or [], depends_view,
                                              iter, ebuild = ebuild, is_new_child = True)
        except (IndexError, RecursionError) as e:
            self.add_error(iter, ebuild, e)
        self.dep_depth = 0
        self.remove(placeholder)
        return True

    def fill_depends_tree(self, treeview, package, ebuild):
        """Fill the dependencies tree for a given ebuild"""
        depends = get_depends(package, ebuild)
        self.clear()
        if depends:
            try:
                remove_bootstrap(depends)
                atomized_depends = atomize_depends_list(depends)
                self.add_atomized_depends_to_tree(atomized_depends, treeview, ebuild = ebuild, is_new_child = True)
            except (IndexError, RecursionError) as e:
                self.add_error(None, ebuild, e)
        else:
            parent_iter = self.insert_before(None, None)
            self.set_value(parent_iter, self.column["depend"], _("None"))
        treeview.set_model(self)

    def add_error(self, parent_iter, ebuild, error):
        """Add a row for dependencies that can not be read, portage does not
           check them before it needs them"""
        debug.dprint(" * DependsTree: error in the dependencies of '%s': %s: %s" % (ebuild, type(error).__name__, error))
        iter = self.insert_before(parent_iter, None)
        self.set_value(iter, self.column["depend"], _("Unknown"))

def remove_bootstrap(depends):
    """remove the !bootstrap? entries from the list"""
    x = 0
    while x < len(depends):
        if depends[x] == "!bootstrap?":
            depends.pop(x) # remove !bootstrap?
            depends.pop(x) # remove (
            level = 1
            while level:
                if depends[x] == "(": level += 1
                if depends[x] == ")": level -= 1
                depends.pop(x)
        else: x += 1

def atomize_depends_list(depends_list, parent = None):
    """Takes a list of the form:
    portage.portdb.aux_get(<ebuild>, ["DEPEND"]).split()
    and arranges it into a list of nested list-like DependAtom()s.
    if more closing brackets are encountered than opening ones then it
    will return, meaning we can recursively pass the unparsed part of the
    list back to ourselves...
    """
    atomized_list = []
    temp_atom = None
    while depends_list:
        item = depends_list[0]
        if item.startswith("||"):
            temp_atom = DependAtom(parent)
            temp_atom.type = 'OPTION'
            if item != "||":
                depends_list[0] = item[2:]
            else:
                depends_list.pop(0)
            item = depends_list[0]
        elif item.endswith("?"):
            temp_atom = DependAtom(parent)
            if item.startswith("!"):
                temp_atom.type = 'NOTUSING'
                temp_atom.useflag = item[1:-1]
            else:
                temp_atom.type = 'USING'
                temp_atom.useflag = item[:-1]
            depends_list.pop(0)
            item = depends_list[0]
        if item.startswith("("):
            if temp_atom is None: # two '(' in a row. Need to create temp_atom
                temp_atom = DependAtom(parent)
                temp_atom.type = 'GROUP'
            if item != "(":
                depends_list[0] = item[1:]
            else:
                group, depends_list = split_group(depends_list)
                temp_atom.children = atomize_depends_list(group, temp_atom)
                if not [a for a in atomized_list if temp_atom == a]:
                # i.e. if temp_atom is not any atom in atomized_list.
                # This is checked by calling DependAtom.__eq__().
                    atomized_list.append(temp_atom)
                temp_atom = None
                continue
            temp_atom.children = atomize_depends_list(depends_list, temp_atom)
            if not [a for a in atomized_list if temp_atom == a]:
            # i.e. if temp_atom is not any atom in atomized_list.
            # This is checked by calling DependAtom.__eq__().
                atomized_list.append(temp_atom)
            temp_atom = None
            continue
        elif item.startswith(")"):
            if item != ")":
                depends_list[0] = item[1:]
            else:
                depends_list.pop(0)
            return atomized_list
        else: # hopefully a nicely formatted dependency
            if [a for a in ['(', '|', ')'] if a in item.split('[')[0]]: # these can be in the use flags, e.g. [doc(-)?]
                debug.dprint(" *** DEPENDS: atomize_depends_list: ILLEGAL ITEM!!! " + \
                    "Please report this to the authorities. (item = %s)" % item)
            temp_atom = DependAtom(parent)
            if item.startswith("!"):
                temp_atom.type = "BLOCKER"
                item = item.lstrip("!")
            elif item.startswith('~'):
                temp_atom.type = "REVISIONABLE"
                item = item[1:]
            else:
                temp_atom.type = "DEP"
            nu = use_required_split(item)
            ns = slot_split(nu[0])
            temp_atom.name = ns[0]
            temp_atom.slot = ns[1]
            temp_atom.required_use = nu[1]
            if not [a for a in atomized_list if temp_atom == a]:
            # i.e. if temp_atom is not any atom in atomized_list.
            # This is checked by calling DependsAtom.__eq__().
                atomized_list.append(temp_atom)
            temp_atom = None
            depends_list.pop(0)
    return atomized_list

def split_group(dep_list):
    """separate out the ( ) grouped dependencies"""
    group = []
    if dep_list[0] != '(':
        debug.dprint("DependsTree: split_group();dep_list passed does not start with a '(', returning")
        return group, dep_list
    dep_list.pop(0)
    nest_level = 0
    while dep_list:
        x = dep_list[0]
        if x in '(':
                nest_level += 1
        elif x in ')':
            if nest_level == 0:
                dep_list.pop(0)
                break
            else:
                nest_level -= 1
        group.append(x)
        dep_list.pop(0)
    return group, dep_list

def get_depends(package, ebuild):
    """returns a list of all the parts of the ebuild's dependencies"""
    if package == None or not ebuild:
        return []
    props = package.get_properties(ebuild)
    return ' '.join([props.bdepend, props.depend, props.rdepend, props.idepend, props.pdepend]).split()
