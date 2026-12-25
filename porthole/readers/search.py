#!/usr/bin/env python3

'''
    Porthole Reader Class: SearchReader

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Brian Dolbec, 
    Daniel G. Taylor and Wm. F. Wheeler, Tommy Iorns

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
import re

from porthole import backends
from porthole.backends.utilities import abs_list
from porthole.readers.commonreader import CommonReader
from porthole.utils import debug

portage_lib = backends.portage_lib


def parse_search(term):
    """returns (text, filters) for what the user has typed, filters is a list of
    (name, value). e.g. 'editor use:gtk is:installed'"""
    words = []
    filters = []
    for word in term.split():
        name, sep, value = word.partition(":")
        if sep and value and (name in ("use", "arch") or (name == "is" and value.lower() in STATES)):
            filters.append((name, value if name == "use" else value.lower()))
        else:
            words.append(word)
    # this one is fast and leaves only a few packages for the other ones
    filters.sort(key=lambda item: item != ("is", "installed"))
    # keep the spaces in a normal search
    return (" ".join(words) if filters else term), filters

def is_testing(package):
    keywords = package.get_properties().get_keywords()
    arch = portage_lib.get_arch()
    return arch not in keywords and "~" + arch in keywords

def is_stable(package):
    return portage_lib.get_arch() in package.get_properties().get_keywords()

def is_masked(package):
    """all versions are in package.mask"""
    return not package.get_latest_ebuild()

# these are about the version that the package list recommends
STATES = {"installed": lambda package: bool(package.get_installed()),
          "stable": is_stable, "testing": is_testing, "masked": is_masked}

def matches(package, filters):
    """returns True if the package matches all filters"""
    for name, value in filters:
        if name == "is":
            okay = STATES[value](package)
        elif name == "use":
            okay = value in abs_list(package.get_properties().get_use_flags())
        else:  # any version that is available for the architecture
            okay = any(value in package.get_properties(ebuild).get_keywords() for ebuild in package.get_versions())
        if not okay:
            return False
    return True


class SearchReader( CommonReader ):
    """Create a list of matching packages to search term"""

    def __init__( self, db_list, search_desc, tmp_search_term, desc_db = None, callback = None ):
        """ Initialize """
        CommonReader.__init__(self)
        self.db_list = db_list
        self.search_desc = search_desc
        self.tmp_search_term = tmp_search_term
        self.desc_db = desc_db or {}
        self.callback = callback
        # hack for statusbar updates
        self.progress = 1
        self.package_list = {}
        self.pkg_count = 0
        self.count = 0
        self.search_term = ''


    def run( self ):
            debug.dprint("READERS: SearchReader(); process id = %d *****************" %os.getpid())
            self.search_term = self.tmp_search_term
            text, filters = parse_search(self.search_term)
            re_object = re.compile(re.escape(text), re.I)
            # no need to sort self.db_list; it is already sorted
            for name, data in self.db_list:
                if self.cancelled:
                    break
                self.count += 1
                # perhaps the description db is stale?
                if (re_object.search(name) or
                        (self.search_desc and re_object.search(self.desc_db.get(data.full_name) or ''))) and self.check(data, filters):
                    self.pkg_count += 1
                    self.package_list[data.full_name] = data
            debug.dprint("READERS: SearchReader(); found %s entries for search_term: %s" %(self.pkg_count,self.search_term))
            self.done = True
            self.do_callback()

    def check(self, package, filters):
        try:
            return matches(package, filters)
        except Exception as e:  # e.g. an error in an ebuild
            debug.dprint("READERS: SearchReader(); '%s': %s: %s" % (package.full_name, type(e).__name__, e))
            return False

    def do_callback(self):
        if self.callback:
            self.callback()
