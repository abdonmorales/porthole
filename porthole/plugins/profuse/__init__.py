#!/usr/bin/env python3
#
'''
    Generic Porthole plug-in module.
    
    Copyright (C) 2004 - 2005 Brian Bockelman, Tommy Iorns, Brian Dolbec.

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

from porthole.sterminal import SimpleTerminal
from porthole.utils import debug
from porthole.utils.utils import is_root, su_command

app = None
manager = None
menuitem1 = None
menuitem2 = None
plugin_name = "PROFUSE: __init__; "
desc = _("Edit USE Variables settings using the Profuse editor")
command = "/usr/bin/profuse"
initialized = False
enabled = False
is_installed = os.path.exists(command)
debug.dprint(plugin_name + " comand: '%s' found = %s." %(command,is_installed))
def new_instance(my_manager):
    global manager, initialized
    if not is_installed:
        debug.dprint(plugin_name + " new_instance: unable to fully initialze: '%s' not found" %command)
        #return False
    manager = my_manager
    initialized = True
    debug.dprint(plugin_name + " new_instance: initialized okay")
    return True

def destroy_instance( ):
    global initialized
    disable_plugin()
    initialized = False
    debug.dprint(plugin_name + " destroy_instance: destroyed")
    return True

def enable_plugin():
    global menuitem1, menuitem2, enabled
    if initialized == False:
        debug.dprint(plugin_name + " enable_plugin: not initialized!")
        return False
    elif not is_installed:
        debug.dprint(plugin_name + " enable_plugin: target command not installed.")
        return False
    elif enabled:
        return True
    debug.dprint(plugin_name + " enable_plugin: generating new menuitem")
    if is_root():
        menuitem1 = manager.new_menuitem(_("Profuse (root mode)"))
        debug.dprint(plugin_name + " enabling plugin to run_as_user user='root'")
        menuitem1.connect("activate", run_as_user)
    else:
        menuitem1 = manager.new_menuitem(_("Profuse (user mode)"))
        debug.dprint(plugin_name + " enabling plugin to run_as_user, user='non-root'")
        menuitem1.connect("activate", run_as_user)
        menuitem2 = manager.new_menuitem(_("Profuse (su mode)"))
        debug.dprint(plugin_name + " enabling plugin to run_as_root, user='non-root'")
        menuitem2.connect("activate", run_as_root)
    enabled = True
    return True

def disable_plugin():
    global menuitem1, menuitem2, enabled
    for menuitem in (menuitem1, menuitem2):
        if menuitem:
            manager.del_menuitem(menuitem)
    menuitem1 = menuitem2 = None
    enabled = False

event_table = {
    "load" : new_instance,
    "reload" : new_instance,
    "unload" : destroy_instance,
    "enable" : enable_plugin,
    "disable" : disable_plugin
}

def run_as_root(*args):
    global app
    app = SimpleTerminal(su_command([command]), False)
    app._run()

def run_as_user(*args):
    global app
    app = SimpleTerminal(command, False)
    app._run()
