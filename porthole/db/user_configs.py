#!/usr/bin/env python3

'''
    Porthole user_configs module
    Holds all portage user config data functions for Porthole

    Copyright (C) 2006 - 2009  Brian Dolbec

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

from porthole import backends, config
from porthole.backends import set_config
from porthole.backends.utilities import read_bash, reduce_flags
from porthole.dialogs.comment import ask_comment
from porthole.dialogs.fileselector import FileSelector
from porthole.utils import debug
from porthole.utils.utils import is_root

portage_lib = backends.portage_lib

## set up this module to act as a user configs data server,
## watch the user configs for changes and auto update

CONFIG_TYPES = ['USE', 'KEYWORDS', 'MASK', 'UNMASK', 'SETS', 'PROVIDED']
CONFIG_FILES = ['package.use', 'package.accept_keywords', 'package.mask', 'package.unmask', 'sets', 'package.provided']
# older names that portage still reads
OLD_CONFIG_FILES = {'package.keywords': 'KEYWORDS'}

 # 'all' being a special atom to be replaced with no leading atom and no version info
CONFIG_MASK_ATOMS = ['=',  '<', '>', '<=', '>=', 'all']

def get_type(file):
    """return the config type of the file, or None if it is not known"""
    for part in file.split("/"):
        if part in CONFIG_FILES:
            return CONFIG_TYPES[CONFIG_FILES.index(part)]
        if part in OLD_CONFIG_FILES:
            return OLD_CONFIG_FILES[part]
    debug.dprint("USER_CONFIGS: get_type(); failed to determine config type for: " + file)
    return None

def parse_flags(words):
    """return the flags from the words after the atom of a line in package.use
    'NAME: flag' is a different way to write 'name_flag' """
    flags = []
    prefix = ''
    for word in words:
        if word.endswith(':'):
            prefix = word[:-1].lower() + '_'
        elif word.startswith('-') and word != '-*':
            flags.append('-' + prefix + word[1:])
        else:
            flags.append(prefix + word)
    return flags


class ConfigAtom:
    def __init__(self, name):
        self.name = name                        # pkg name
        self.atom = ''                             # the complete atom as written in the file
        self.type = None                         # package.use, package.keywords, etc.
        self.version = ''                          # specific version if defined
        self.atoms = ''                            # any atoms if defined
        self.value = []                              # any keywords, use flags, etc.
        self.file = ''                                 # the file the atom was found in

    def __repr__(self): # called by the "print" function
        """Returns a human-readable string representation of the ConfigAtom
        (used by the "print" statement)."""
        line = self.acpv()
        line = line + ' ' +' '.join(self.value)
        line = line + '  ==> ' + self.file
        return line

    def get_line(self):
        return self.__repr__()

    def acpv(self):
        if self.atom:
            return self.atom
        _acpv = self.atoms +self.name
        if self.version != '':
            _acpv = _acpv + '-'+ self.version
        return _acpv

class UserConfigs:
    """get and store all user configs data"""

    def __init__(self):
        debug.dprint("USER_CONFIGS: __init__()")
        # main index files
        self.db = {}
        self.sources = {}
        for mytype in CONFIG_TYPES:
            self.db[mytype] = {}
            self.sources[mytype] = {}
        root = os.path.join(portage_lib.settings.config_root, portage_lib.settings.user_config_dir)
        # portage reads the older ones first
        for file in [*OLD_CONFIG_FILES, *CONFIG_FILES, 'profile/package.provided']:
            self.load(os.path.join(root, file))

    def load(self, myfilename, recursive = True):
        lines = []
        debug.dprint("USER_CONFIGS: load(); myfilename = %s, recursive = %s, isdir = %s" %(myfilename, str(recursive), str(os.path.isdir(myfilename))))
        if recursive and os.path.isdir(myfilename):
            dirlist = os.listdir(myfilename)
            dirlist.sort()
            debug.dprint("USER_CONFIGS: load(); dirlist = %s" %str(dirlist))
            for f in dirlist:
                if not f.startswith(".") and not f.endswith("~"):
                    self.load(os.path.join(myfilename, f), recursive)
        elif os.path.exists(myfilename):
            debug.dprint("USER_CONFIGS: load(); not a directory... so load the file: %s" %myfilename)
            lines = read_bash(myfilename)
            self.atomize(lines, myfilename, self.db, self.sources)

    def atomize(self, lines, source, db, sources):
        """takes a list of items and creates db records of the package and values"""
        mytype = get_type(source)
        if mytype == None:
            debug.dprint("USER_CONFIGS: atomize(); UNABLE to determine mytype for file: " + str(source))
            debug.dprint("USER_CONFIGS: atomize(); returning without processing file")
            return
        debug.dprint("USER_CONFIGS: atomize(); source = %s, mytype = %s"  %(str(source),str(mytype)))
        for line in lines:
            values = line.partition('#')[0].split()
            if not values:
                continue
            name,atoms, version = portage_lib.split_atom_pkg( values[0] )
            if not name:  # e.g. a @set, or an error in the file
                debug.dprint("USER_CONFIGS: atomize(); no package atom: %s" % line)
                continue
            atom = ConfigAtom(name)
            atom.atom = values[0]
            atom.atoms = atoms
            atom.version = version
            atom.file = source
            atom.type = mytype
            atom.value = parse_flags(values[1:]) if mytype == 'USE' else values[1:]
            # index by name
            if name in db[mytype]:
                db[mytype][name].append(atom)
            else:
                db[mytype][name] = [atom]
            # index by source
            if source in sources[mytype]:
                sources[mytype][source].append(atom)
            else:
                sources[mytype][source] = [atom]

    def get_atom(self, mytype, name = None, ebuild = None):
        """returns a list of the atoms for a package name or the package of an ebuild"""
        if mytype not in CONFIG_TYPES:
            return []
        if not name and ebuild:
            name = portage_lib.get_full_name(ebuild)
        return self.db[mytype].get(name, [])[:]

    def get_matching_atoms(self, mytype, name = None, ebuild = None):
        """returns a list of the atoms like get_atom(), but includes those with
        wildcards, e.g. */* """
        name = name or portage_lib.get_full_name(ebuild)
        category = name.split('/')[0]
        names = ['*/*', category + '/*', '*/' + name.split('/')[-1], name]
        return [atom for item in names for atom in self.get_atom(mytype, item)]

    def get_types(self):
        """returns a list of the valid config types"""
        return CONFIG_TYPES

    def get_useflags(self, ebuild):
        """returns a list of the useflags that are configured for the ebuild"""
        atoms = self.get_atom('USE', None, ebuild)
        myflags = []
        for atom in atoms:
            myflags = myflags + atom.value
        myflags = reduce_flags(myflags)
        return myflags

    def get_user_config(self, mytype, name=None, ebuild=None):
        """
        Function for parsing package.use, package.mask, package.unmask
        and package.keywords.
        
        Returns /etc/portage/<file> as a dictionary of ebuilds, with
        dict[ebuild] = list of flags.
        If name is given, it will be parsed for ebuilds with xmatch('match-all'),
        and only those ebuilds will be returned in dict.
        
        If <ebuild> is given, it will be matched against each line in <file>.
        For package.use/keywords, a list of applicable flags is returned.
        For package.mask/unmask, a list containing the matching lines is returned.
        """
        masktypes = ['MASK', 'UNMASK']
        if mytype not in ['USE', 'KEYWORDS'] + masktypes:
            return None
        if ebuild:
            result = []
            for atom in self.get_matching_atoms(mytype, name, ebuild):
                if portage_lib.xmatch('match-list', atom.acpv(), mylist=[ebuild]):
                    if mytype in masktypes:
                        result.append(atom.acpv())
                    else:
                        result.extend(atom.value)
            return result
        if name:
            ebuilds = portage_lib.xmatch('match-all', name)
            atoms = self.get_matching_atoms(mytype, name)
        else:
            ebuilds = None
            atoms = [atom for matches in self.db[mytype].values() for atom in matches]
        flags = {}
        for atom in atoms:
            acpv = atom.acpv()
            if ebuilds is None:
                matches = portage_lib.xmatch('match-all', acpv)
            else:
                matches = portage_lib.xmatch('match-list', acpv, mylist=ebuilds)
            for ebuild in matches:
                flags.setdefault(ebuild, []).extend(atom.value)
        return flags

    def get_target_file(self, mytype, atoms, adding, parent_window):
        """returns the name of the file to change for a list of atoms (strings),
        or None if there is nothing to change or if the user cancelled"""
        # use the file that has the same atom, or else one for the same package
        found = [atom for item in atoms
                 for atom in self.get_atom(mytype, portage_lib.get_full_name(item))]
        found.sort(key=lambda atom: atom.acpv() not in atoms)  # sort is stable
        if found:
            return found[0].file
        if not adding:
            return None
        config_path = os.path.join(portage_lib.settings.config_root, portage_lib.settings.user_config_dir)
        target = CONFIG_FILES[CONFIG_TYPES.index(mytype)]
        for old_file, old_type in OLD_CONFIG_FILES.items():
            if (old_type == mytype and not os.path.exists(os.path.join(config_path, target))
                    and os.path.exists(os.path.join(config_path, old_file))):
                target = old_file  # the user still uses it
        target_path = os.path.join(config_path, target)
        if not os.path.isdir(target_path):
            return target_path
        # there can be several files, bring up a file selector dialog
        file_picker = FileSelector(parent_window or config.Mainwindow, os.path.join(target_path, target),
                                   overwrite_confirm = False)
        filename = file_picker.get_filename(_("Porthole: Please select the %s file to use") % target)
        if not filename:
            return None
        return os.path.join(target_path, filename)

    def set_user_config( self, mytype, name='', ebuild='', add='', remove='', callback=None, parent_window = None,
                         comment=''):
        """
        Adds <name> or <ebuild> to the file for <mytype> with flags <add>.
        If an existing entry is found, items in <remove> are removed and <add> is added.
        
        If <name> and <ebuild> are not given then lines starting with something in
        remove are removed, and items in <add> are added as new lines.
        The <comment> is written above the line.
        """
        if mytype not in CONFIG_TYPES:
            debug.dprint("USER_CONFIGS: set_user_config(): unsupported config mytype '%s'" % mytype)
            return False
        if isinstance(add, str):
            add = add.split()
        if isinstance(remove, str):
            remove = remove.split()
        # without a name and ebuild the items to add and remove are the atoms
        atoms = [item for item in (name, ebuild) if item] or add + remove
        file = self.get_target_file(mytype, atoms, bool(add), parent_window)
        debug.dprint("USER_CONFIGS: set_user_config(): file = %s" % file)
        if not file:
            if callback and not add:  # nothing to remove, so it is done
                callback()
            return False

        def finished(*args):
            self.set_config_callback(mytype, file, callback)

        # a file is replaced by a new one, so write access to the directory is needed
        if is_root() or os.access(os.path.dirname(file), os.W_OK):
            okay = set_config.set_user_config(file, name, ebuild, comment, add, remove)
            finished()
            return okay
        portage_lib.run_set_config(finished, file=file, name=name, ebuild=ebuild, comment=comment, add=add, remove=remove)
        return True

    def ask_and_set(self, mytype, parent_window=None, **kwargs):
        """like set_user_config(), but lets the user add a comment or cancel it"""
        atom = kwargs.get('name') or kwargs.get('ebuild')
        add = kwargs.get('add') or []
        if isinstance(add, str):
            add = add.split()
        entry = ' '.join([atom, *add] if atom else add)
        message = _("Add this to %(file)s?\n\n%(entry)s") % {
            'file': CONFIG_FILES[CONFIG_TYPES.index(mytype)], 'entry': entry}
        comment = ask_comment(parent_window or config.Mainwindow, message)
        if comment is None:
            return False
        return self.set_user_config(mytype, parent_window=parent_window, comment=comment, **kwargs)

    def set_config_callback(self, mytype, file, callback):
        debug.dprint(" * USER_CONFIGS: set_config_callback():" )
        self.reload_file(mytype, file)
        # This is slow, but otherwise portage doesn't notice the change.
        portage_lib.reload_portage()
        if callback:
            debug.dprint(" * USER_CONFIGS: set_config_callback(): doing callback()" )
            callback()

    def reload_file(self, mytype, file):
        """reload a config file due to changes"""
        debug.dprint(" * USER_CONFIGS: reload_file(): mytype = " + mytype + ", file = " + file )
        # delete the old records
        for atom in self.sources[mytype].pop(file, []):
            self.db[mytype][atom.name].remove(atom)
        self.load(file)

    def get_source_keys(self, mytype):
        return list(self.sources[mytype].keys())

    def get_source_atoms(self, mytype, filename):
        return self.sources[mytype][filename]

    def get_source_cplist(self, mytype, key):
        newlist = []
        for atom in self.sources[mytype][key]:
            newlist.append(atom.name)
        return newlist[:]
