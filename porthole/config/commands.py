#!/usr/bin/env python3

"""
    Porthole commands
    The package manager commands, which can be changed with a file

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

import configparser
import re

from porthole.utils import debug

SYSTEM_FILE = "/etc/porthole/commands.conf"

DEFAULTS = {
    "commands": {
        "emerge": "emerge",
        "unmerge": "emerge --unmerge",
        "world": "@world",
    },
    # an option that is empty is left out, except pretend
    "options": {
        "pretend": "--pretend",
        "fetch": "--fetchonly",
        "verbose": "--verbose",
        "update": "--update",
        "nospinner": "--nospinner",
        "noreplace": "--noreplace",
        "oneshot": "--oneshot",
        "keep_going": "--keep-going",
        "resume": "--resume",
        "skipfirst": "--skipfirst",
    },
}


class Commands:
    """The commands and options to run. The files only need to have the ones
    that are different from the DEFAULTS, the last file is the most important"""

    def __init__(self, *files):
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        for name in files:
            try:
                parser.read(name, encoding="utf-8")
            except (configparser.Error, UnicodeError) as e:
                debug.dprint("COMMANDS: '%s' is not used, there is an error in it: %s" % (name, e))
        for section, values in DEFAULTS.items():
            for key, value in values.items():
                found = parser.get(section, key, fallback=value).strip()
                # without pretend the command would change the system
                if not found and (section == "commands" or key == "pretend"):
                    found = value
                setattr(self, key, " ".join(found.split()))
        # [[command, label], ...]
        self.sync = [[command.strip(), label] for label, command in parser.items("sync") if command.strip()] \
            if parser.has_section("sync") else []

    def options(self, *names):
        """returns a string with the options, with a space around it"""
        return " " + "".join(getattr(self, name) + " " for name in names if getattr(self, name))

    def merge_pattern(self):
        """returns a regular expression for the names of the commands that merge packages"""
        return "|".join(re.escape(name) for name in dict.fromkeys([self.emerge, DEFAULTS["commands"]["emerge"]]))
