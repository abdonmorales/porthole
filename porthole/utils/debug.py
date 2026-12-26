#!/usr/bin/env python3

'''
    Porthole debug module
    Holds common debug functions for Porthole

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor
    Brian Dolbec, Wm. F. Wheeler, Tommy Iorns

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

from sys import stderr


def __dummy(*args):
    pass


debug = False
debug_target = "ALL"

# this is replaced by set_debug(), so always call it as debug.dprint()
dprint = __dummy

def set_debug(mode):
    """Turn the debug output on or off"""
    global debug, dprint
    if mode:
        dprint = _dprint
    else:
        dprint = __dummy
    debug = mode

def _dprint(message):
    """Print debug message if debug is true."""
    message = str(message)
    if debug_target == "ALL" or debug_target in message:
        # it can be from an ebuild, do not let that control the terminal
        print(''.join(char if char.isprintable() or char in '\n\t' else repr(char)[1:-1] for char in message),
              file=stderr)
