#!/usr/bin/env python3

"""
    Porthole masked packages
    Finds out what has to be changed to be able to emerge a masked package

    Copyright (C) 2026 Abdon Morales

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

from porthole.backends import portage_lib
from porthole.backends.version_sort import ver_sort

KEYWORD, MASK, NO_KEYWORD = "keyword", "mask", "no keyword"


class Change:
    """A masked ebuild, and the changes in the user's configuration that unmask it"""

    def __init__(self, ebuild, reasons, package_name=None):
        self.ebuild = ebuild
        self.reasons = reasons
        # [(type, arguments for set_user_config())]
        self.configs = []
        if KEYWORD in reasons:
            keyword = "~" + portage_lib.get_arch()
            if package_name and reasons == [KEYWORD]:
                # also accept its next versions, or else it could not be updated
                self.configs.append(("KEYWORDS", {"name": package_name, "add": [keyword]}))
            else:
                self.configs.append(("KEYWORDS", {"ebuild": "=" + ebuild, "add": [keyword]}))
        elif NO_KEYWORD in reasons:
            self.configs.append(("KEYWORDS", {"ebuild": "=" + ebuild, "add": ["**"]}))
        if MASK in reasons:
            self.configs.append(("UNMASK", {"add": ["=" + ebuild]}))


def find_change(package, ebuild=None):
    """returns the Change to be able to emerge the ebuild, or any version of
    the package. None if it is not masked, or if porthole can't change that"""
    if ebuild:
        candidates = [ebuild]
    elif package.get_best_ebuild():
        return None
    else:
        candidates = ver_sort(package.get_versions())[::-1]
    changes = []
    for candidate in candidates:
        reasons = portage_lib.get_masking_status(candidate)
        if reasons and all(reason in (KEYWORD, MASK, NO_KEYWORD) for reason in reasons):
            changes.append(Change(candidate, reasons, None if ebuild else package.full_name))
    # prefer the newest one that only needs the testing keyword, then one that has
    # no keywords (often a live ebuild), then one that is masked for a reason
    changes.sort(key=lambda change: (MASK in change.reasons, NO_KEYWORD in change.reasons))
    return changes[0] if changes else None
