#!/usr/bin/env python3

'''
    Porthole's Version string list sorting functions that follows portages
    rules for comparing versions.

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Brian Dolbec, 
    Daniel G. Taylor and Wm. F. Wheeler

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

import functools

from portage.versions import vercmp


def compare_versions(a, b):
    """ comparison function for version strings according to portage's rules """
    return vercmp(a, b) or 0

def ver_sort(versions):
    """returns the cat/pkg-version list sorted according to portage's versioning rules"""
    from porthole import backends  # imported here to avoid a circular import
    get_version = backends.portage_lib.get_version
    return sorted(versions, key=functools.cmp_to_key(
        lambda a, b: compare_versions(get_version(a), get_version(b))))
