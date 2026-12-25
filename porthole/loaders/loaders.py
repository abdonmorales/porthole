#!/usr/bin/env python3

'''
    Porthole loader functions
    The main interface the user will interact with

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Brian Dolbec, 
    Daniel G. Taylor, Wm. F. Wheeler, Tommy Iorns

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
import threading
import webbrowser
from gettext import gettext as _
from pathlib import Path
from urllib.parse import urlsplit

from porthole import config
from porthole.backends import portage_lib
from porthole.utils import debug

# names of the files that load_textfile() can load
TEXTFILES = {"version_ebuild": "ebuild"}

# types of links that may be opened. The homepages come from the ebuilds, so
# local files are not allowed: they could be opened by any program.
URL_SCHEMES = ("http", "https", "ftp")

# the part of a text file that is shown (characters), it can be from an overlay
MAX_SIZE = 2 ** 20
# the most tabs in one line, GTK needs minutes to show 100000 of them
MAX_TABS = 1000

def limit_tabs(text):
    """replaces the tabs with spaces in each line that has too many of them"""
    if text.count("\t") <= MAX_TABS:
        return text
    return "\n".join(line.replace("\t", " ") if line.count("\t") > MAX_TABS else line for line in text.split("\n"))

def get_textfile(path):
    debug.dprint("LOADERS: get_textfile(): loading from: " + path)
    with open(path, encoding='utf-8', errors='replace') as f:
        return limit_tabs(f.read(MAX_SIZE))

def load_textfile(view, package, mode, version = None):
        """ Load and display a text file associated with a package """
        name = TEXTFILES[mode]
        path = ''
        if package:
            debug.dprint("LOADERS; load_textfile(): %s for '%s', version = %s" % (mode, package.full_name, version))
            path = portage_lib.get_path(version)
        else:
            debug.dprint("LOADERS: No package sent to load_textfile()!")
        if not path:
            view.set_text(_("%s Not Available") % name)
            return
        try:
            data = get_textfile(path)
        except OSError as e:
            debug.dprint("LOADERS: load_textfile(); %s" % e)
            view.set_text(_("%s Not Available") % name)
            return
        view.set_text(data or _("%s is Empty") % name)

def load_installed_files(window, view, package = None, ebuild = None):
        """Obtain and display list of installed files for a package,
        if installed."""
        if not package:
            debug.dprint("LOADERS: No package sent to load_installed_files!")
            view.set_text(_("No data currently available.\n" \
                            "The package may not be installed"))
            return
        debug.dprint("LOADERS: load_installed_files(); package = %s, ebuild = %s" %(package.full_name,ebuild))
        installed = package.get_installed()
        if ebuild not in installed:
            ebuild = package.get_latest_installed()
        window.set_sensitive(bool(ebuild))
        if not ebuild:
            view.set_text(_("Not installed"))
            return
        installed_files = portage_lib.get_installed_files(ebuild)
        d= {"installed_count" : len(installed_files), "ebuild" : ebuild}
        view.set_text((_("%(installed_count)i installed files for: %(ebuild)s \n\n") % d)
                            + "\n".join(installed_files))


def load_web_page(name):
    """Try to load a web page in the default browser"""
    if urlsplit(name).scheme.lower() not in URL_SCHEMES:
        debug.dprint("LOADERS: load_web_page(); not a web page: '%s'" % name)
        return
    start_browser(name)

def load_local_page(path):
    """Show a file that belongs to porthole or portage in the default browser"""
    start_browser(Path(path).as_uri())

def start_browser(name):
    debug.dprint("LOADERS: start_browser(); starting browser thread")
    # quit even if this thread is still running
    threading.Thread(target=open_browser, args=(name,), daemon=True).start()

def load_help_page(name):
    """Load a locale-specific help page with the default browser."""
    debug.dprint("LOADERS: load_help_page: %s" % name)
    helpdir = os.path.join(config.Prefs.DATA_PATH, 'help')
    lc = config.Prefs.globals.LANG or "en"
    for lang in (lc, lc.split('_')[0], "en", ""):
        path = os.path.join(helpdir, lang, name)
        if os.access(path, os.R_OK):
            load_local_page(path)
            return True
    debug.dprint(" * LOADERS: failed to find help file '%s' with LANG='%s'!" % (name, lc))
    return False

def open_browser(name):
    """open a web page with the browser from the preferences, or else with
       the default browser"""
    command = config.Prefs.globals.custom_browser_command
    try:
        if config.Prefs.globals.use_custom_browser and command:
            if '%s' not in command:  # needed to get a generic browser
                command += ' %s'
            okay = webbrowser.get(command).open(name)
        else:
            okay = webbrowser.open(name)
    except (webbrowser.Error, OSError, ValueError) as e:
        debug.dprint("LOADERS: open_browser(); %s" % e)
        okay = False
    if not okay:
        debug.dprint("LOADERS: failed to open '%s'" % name)
