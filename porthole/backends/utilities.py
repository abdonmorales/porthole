#!/usr/bin/env python3

"""
    Backends Utilities
    helper functions for the portage libraries and/or porthole

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor,
    Wm. F. Wheeler, Brian Dolbec, Tommy Iorns

    Copyright: 2005 Brian Harring <ferringb@gmail.com>
    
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
"""

import datetime
from gettext import gettext as _

from porthole import backends
from porthole.utils import debug

portage_lib = backends.portage_lib

# And now for some code stolen from pkgcore :)
# Copyright: 2005 Brian Harring <ferringb@gmail.com>
# License: GPL2
def iter_read_bash(bash_source):
    """read file honoring bash commenting rules.  Note that it's considered good behaviour to close filehandles, as such, 
        either iterate fully through this, or use read_bash instead.
        once the file object is no longer referenced, the handle will be closed, but be proactive instead of relying on the 
        garbage collector."""
    try:
        if isinstance(bash_source, str):
            bash_source = open(bash_source, encoding='utf-8', errors='replace')
        with bash_source:
            for s in bash_source:
                s = s.strip()
                if s and not s.startswith("#"):
                    yield s
    except OSError as e:
        debug.dprint("BACKENDS Utilities: iter_read_bash(); %s" % e)

def read_bash(bash_source):
    return list(iter_read_bash(bash_source))
# end of stolen code

def sort(names):
    """sort in alphabetic instead of ASCIIbetic order"""
    return sorted(names, key=str.upper)


def get_sync_info():
    """gets and returns the timestamp info saved during
        the last portage tree sync"""
    # the first one exists after a sync with rsync or a snapshot, the others
    # in the git repositories
    for name in ("timestamp", "timestamp.chk", "timestamp.commit"):
        try:
            with open(portage_lib.settings.portdir + "/metadata/" + name, encoding='utf-8', errors='replace') as f:
                data = f.read().strip()
        except OSError as e:
            debug.dprint("BACKENDS Utilities: get_sync_info(); %s" % e)
            continue
        if name == "timestamp.commit":  # <commit> <seconds> <date>
            try:
                data = datetime.datetime.fromtimestamp(int(data.split()[1])).strftime("%c")
            except (IndexError, ValueError, OverflowError):
                continue
        if data:
            return data, True
    return _("Unknown"), False

def reduce_flags(flags):
    """function to reduce a list of 'USE' flags to their final setting"""
    myflags = []
    for x in flags:
        x = x.lstrip("+")
        if not x:
            continue
        if x == "-*":  # turns off all the previous flags
            myflags = []
            continue

        if x[0] == "-":
            try:
                myflags.remove(x[1:])
            except ValueError:
                pass
        elif "-" + x in myflags:
            myflags.remove("-" + x)
        if x not in myflags:
            myflags.append(x)

    return myflags

def get_reduced_flags(ebuild):
    """function to get all use flags for an ebuild or package and reduce them to their final setting"""
    from porthole.db import userconfigs  # avoid a circular import problem
    # Check package.use to see if it applies to this ebuild at all
    package_use_flags = (userconfigs.get_user_config('USE', ebuild=ebuild) if ebuild else None) or []
    return reduce_flags(portage_lib.settings.SystemUseFlags + package_use_flags)

def abs_flag(flag):
    if flag[:1] in ["+","-"]:
        return flag[1:]
    else:
        return flag

def abs_list(the_list):
    # leave out a + or - without a name
    return [flag for flag in map(abs_flag, the_list) if flag]

def slot_split(mydep):
    colon = mydep.rfind(":")
    if colon != -1:
        return [mydep[:colon], mydep[colon+1:]]
    return [mydep, '']

def use_required_split(mydep):
    brace = mydep.find("[")
    if brace != -1:
        brace2 = mydep.rfind("]")
        return [mydep[:brace], mydep[brace+1:brace2]]
    return [mydep, '']

def filter_flags(myuse, use_expand_hidden, usemasked, useforced):
    """return the list of use flags without those that the user can not set"""
    # clean out some environment flags, since they will most probably be confusing for the user
    hidden = tuple(name.lower() + "_" for name in use_expand_hidden)
    # clean out any arch's, and any from usemasked or useforced that are still there
    unwanted = set(portage_lib.get_archlist()).union(usemasked, useforced)
    return [flag for flag in myuse
            if not abs_flag(flag).startswith(hidden) and abs_flag(flag) not in unwanted]
