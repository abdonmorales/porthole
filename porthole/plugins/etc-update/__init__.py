#!/usr/bin/env python3
#
'''
    Porthole plug-in to update the configuration files with etc-update, which
    is a part of Portage. It replaces the etc-proposals plug-in, because that
    program is not available in Gentoo anymore.

    Copyright (C) 2004 - 2008 Brian Bockelman, Tommy Iorns, Brian Dolbec.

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

import os.path
from gettext import gettext as _

from porthole.utils import debug
from porthole.utils.utils import is_root, root_prefix

manager = None
menuitem = None
plugin_name = "ETC-UPDATE: "
desc = _("Merge the new versions of configuration files in /etc with etc-update, in the terminal window")
command = "/usr/sbin/etc-update"
is_installed = os.path.exists(command)
debug.dprint(plugin_name + "command: '%s' found = %s." % (command, is_installed))

def new_instance(my_manager):
    global manager
    manager = my_manager
    return True

def destroy_instance():
    disable_plugin()
    return True

def enable_plugin():
    global menuitem
    if manager is None or not is_installed:
        debug.dprint(plugin_name + "enable_plugin(): not possible")
        return False
    if menuitem is None:
        menuitem = manager.new_menuitem(_("Update configuration files"))
        menuitem.connect("activate", run)
    return True

def disable_plugin():
    global menuitem
    if menuitem is not None:
        manager.del_menuitem(menuitem)
        menuitem = None

event_table = {
    "load" : new_instance,
    "reload" : new_instance,
    "unload" : destroy_instance,
    "enable" : enable_plugin,
    "disable" : disable_plugin
}

def run(*args):
    """run it in the terminal window, it asks what to do with each file"""
    manager.run_command("etc-update", command if is_root() else root_prefix() + command)
