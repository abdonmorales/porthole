#!/usr/bin/env python3

'''
    Porthole Utils Module
    Holds common functions for Porthole

    Copyright (C) 2003 - 2009 Fredrik Arnerup, Daniel G. Taylor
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


import datetime
import grp
import os
import pwd
import re
import shlex
from gettext import gettext as _

from porthole import config
from porthole.utils import debug


def get_icon_for_package(package):
    """Return an icon for a package"""
    # if it's installed, find out if it can be upgraded
    if package and package.get_installed():
        icon = "gtk-yes"
    else:
        # just put blank icon if not installed
        icon = ''
    return icon

def get_icon_for_upgrade_package(package):
    """Return an icon and foreground text color for a package"""
    if not package:
        return '', 'blue'
    #  find out if it can be upgraded
    if package.is_upgradable() == 1:  # 1 for only upgrades (no downgrades)
        icon = "gtk-go-up"
        color = config.Prefs.views.upgradable_fg
    else: # it's a downgrade
        icon = "gtk-go-down"
        color = config.Prefs.views.downgradable_fg
    return icon, color

def is_root():
    """Returns true if process runs as root."""
    return os.geteuid() == 0

def read_access():
    """Return true if user is root or a member of the portage group."""
    # Note: you don't have to be a member of portage to read the database,
    # but portage caching will not work
    try:
        portage = grp.getgrnam("portage")[2]
    except KeyError:
        portage = 250  # the gid that Gentoo assigns to it
    return is_root() or (portage in (os.getgroups() + [os.getegid()]))

sudo_x_ok = os.access('/usr/bin/sudo', os.X_OK)
doas_x_ok = os.access('/usr/bin/doas', os.X_OK)
pkexec_x_ok = os.access('/usr/bin/pkexec', os.X_OK)

# prompt that the terminal recognizes to ask the user for the password
SUDO_PREFIX = 'sudo -p "Password: " '

def root_prefix():
    """ return the command prefix needed to run a terminal command as root,
        or an empty string if no tool that can do it is available """
    if sudo_x_ok:
        return SUDO_PREFIX
    if doas_x_ok:
        return 'doas '
    if pkexec_x_ok:
        return 'pkexec '
    return ''

def split_root_prefix(command):
    """ return a (prefix, command) tuple, prefix is an empty string if the
        command does not start with one of the prefixes from root_prefix() """
    for prefix in (SUDO_PREFIX, 'sudo ', 'doas ', 'pkexec '):
        if command.startswith(prefix):
            return prefix, command[len(prefix):]
    return '', command

def can_sudo():
    """ return True if there is a tool to run a terminal command as root """
    return root_prefix() != ''

def shell_variable(name, value, quote='"'):
    """ return the string to set an environment variable in a shell command.
        The value can come from an ebuild, so it could contain anything """
    if re.fullmatch(r"[\w+@.~*/ -]*", value, re.ASCII):
        return name + '=' + quote + value + quote
    return name + '=' + shlex.quote(value)

def resume_command(command, options=''):
    """ return the command to resume an emerge command that was stopped. It is
        returned unchanged if it is not one that merges packages """
    prefix, args = split_root_prefix(command)
    commands = config.Prefs.commands
    match = re.match(r"""((?:env\s+)?(?:\w+=(?:'[^']*'|"[^"]*"|[^\s'"])*\s+)*(?:%s))(?=\s)(.*)"""
                     % commands.merge_pattern(), args, re.DOTALL)
    # emerge does not accept package names together with --resume, it gets them
    # and the other options from the list that it saved
    if (not match or not commands.resume or re.search("[;&|<>`$()\n]", match.group(2)) or pretend_check(match.group(2))
            or re.search(r"\s(-[a-zA-Z]*[CcfFPs]|--(unmerge|prune|depclean|clean|fetch\S*|search\S*|sync|config))(\s|$)",
                         match.group(2))):
        return command
    return prefix + match.group(1) + " " + commands.resume + options

def su_command(argv):
    """ return the command string to run argv, a list of strings, as root
        with the su client that is set in the preferences """
    su = config.Prefs.globals.su
    command = shlex.join(argv)
    client = os.path.basename(su.split()[0]) if su.strip() else ''
    if su.strip() == 'su':
        su = 'su -c'
    if client in ('gksudo', 'gksu', 'gnomesu', 'kdesu') or (client == 'su' and su.split()[-1] == '-c'):
        # these take the whole command as one argument
        return su + ' ' + shlex.quote(command)
    if su.strip() == 'sudo':
        su = SUDO_PREFIX.strip()
    return (su + ' ' + command).strip()

gksudo_x_ok = os.access('/usr/bin/gksudo', os.X_OK)
gksu_x_ok = os.access('/usr/bin/gksu', os.X_OK)
gnomesu_x_ok = os.access('/usr/bin/gnomesu', os.X_OK)
kdesu_x_ok = os.access('/usr/bin/kdesu', os.X_OK)

def can_gksu(specific=None):
    """ return True if the specific su client, or any if None, is available """
    clients = {
        'doas': doas_x_ok,
        'sudo': sudo_x_ok,
        'pkexec': pkexec_x_ok,
        'gksudo': gksudo_x_ok,
        'gksu': gksu_x_ok,
        'gnomesu': gnomesu_x_ok,
        'kdesu': kdesu_x_ok,
    }
    if not specific:
        return any(clients.values())
    return clients.get(specific)

def get_treeview_selection( treeview, num = None):
        """Get the value of whatever is selected in a treeview,
        num is the column, if num is nothing, the iter is returned.
        If several rows are selected then it is the one with the cursor"""
        from gi.repository import Gtk  # most of this module does not need it
        selected = treeview.get_selection()
        if selected.get_mode() == Gtk.SelectionMode.MULTIPLE:
            model, paths = selected.get_selected_rows()
            cursor = treeview.get_cursor()[0]
            path = cursor if cursor in paths else paths[0] if paths else None
            iter = model.get_iter(path) if path else None
        else:
            model, iter = selected.get_selected()
        selection = iter
        if iter:
            if num:
                selection = model.get_value(iter, num)
        return selection

def shorten(text, length):
    """returns the text for a label or a dialog that has to fit on the screen"""
    return text if len(text) <= length else text[:length] + "..."

def get_user_home_dir():
    """Return the path to the current user's home dir"""
    return pwd.getpwuid(os.getuid())[5]

def environment():
    """returns a copy of the environment, set up to run sub processes"""
    env = os.environ.copy()
    env["FEATURES"] = (env.get("FEATURES", "") + " notitles").strip()
    if "PORTAGE_ELOG_SYSTEM" in env:
        modules = env["PORTAGE_ELOG_SYSTEM"].split()
        if 'echo' in modules:
            modules.remove('echo')
            env["PORTAGE_ELOG_SYSTEM"] = ' '.join(modules)
            debug.dprint("UTILS: environment(); Found 'echo' in PORTAGE_ELOG_SYSTEM. Removed for porthole's use only, it now is: " + str(env["PORTAGE_ELOG_SYSTEM"]))
    return env


# the part of emerge.log that is read, from its end (bytes). The log belongs to
# the user that runs the builds, so there can be anything in it.
MAX_LOG_SIZE = 64 * 2 ** 20
MAX_LOG_LINE = 1000

class BadLogFile(Exception):
    """ Raised when we encounter errors parsing the log file."""

def estimate(package_name, log_file_name="/var/log/emerge.log"):
    """ Estimates, based on previous emerge operations, how long it would
        take to compile a particular package on the system. 
        
        This function returns a datetime.timedelta with the average duration
        of the compilation of a package.

        When unable to determine an average, the function returns None. """
    # e.g. "1600000000:  >>> emerge (1 of 2) sys-libs/zlib-1.3 to /"
    pattern = re.compile(r"^(\d{1,10}):\s+(>>>|::: completed) emerge \(\d+ of \d+\) ([^/\s]+/%s-\d\S*)"
                         % re.escape(package_name))
    started = {}  # start time of the merges that have not finished yet
    durations = []
    try:
        with open(log_file_name, 'rb') as log_file:
            log_file.seek(max(0, os.fstat(log_file.fileno()).st_size - MAX_LOG_SIZE))
            for line in iter(lambda: log_file.readline(MAX_LOG_LINE).decode('utf-8', 'replace'), ''):
                match = pattern.match(line)
                if not match:
                    continue
                when, action, cpv = match.groups()
                if action == '>>>':
                    # If it already was started, then emerge probably died before
                    # finishing what it was doing. Ignore it and use the new one.
                    started[cpv] = int(when)
                elif cpv in started:
                    durations.append(int(when) - started.pop(cpv))
    except OSError as e:
        raise BadLogFile(_("Error reading emerge log file.  Check file permissions, or check for corrupt log file.")) from e
    if durations:
        return datetime.timedelta(seconds=sum(durations) / len(durations))
    return None

def pretend_check(command_string):
    """ return True if the command has the --pretend or -p option """
    command = split_root_prefix(command_string)[1]
    try:
        args = shlex.split(command)
    except ValueError:  # unbalanced quotes
        args = command.split()
    return any(arg in ('--pretend', config.Prefs.commands.pretend) or re.match(r"-[^-]*p", arg) for arg in args)

def help_check(command_string):
    return "--help" in command_string

def info_check(command_string):
    return re.search("emerge (--)?info", command_string) is not None

def get_set_name(file):
        if file:
            return file.split('/sets/')[-1].replace("/","-")
