#!/usr/bin/env python3

'''
    Porthole
    A graphical frontend to Portage

    Copyright (C) 2003 - 2009 Fredrik Arnerup and Daniel G. Taylor,
    Brian Dolbec, William F. Wheeler, Brian Bockelman, Tommy Iorns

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

import gettext
import locale
import os
import sys
from getopt import GetoptError, getopt

APP = 'porthole'
LOG_FILE_DIR = "/var/log/porthole"
DB_FILE_DIR = "/var/db/porthole"
CHOICES = {"portage": 'portagelib', "pkgcore": 'pkgcore_lib', "dbus": "dbus_main"}
# the glade, help, pixmaps, i18n... directories are installed with the modules
DATA_PATH = os.path.dirname(os.path.abspath(__file__)) + "/"
i18n_DIR = DATA_PATH + 'i18n'


def usage():
    """print the command line options"""
    tabs = "\t\t"
    print("Usage: porthole [OPTION...]\n")
    print("  -h, --help" + tabs + "Show this help message")
    print("  -l, --local" + tabs +
          "Run a local version (use modules in current directory)")
    print("  -v, --version" + tabs + "Output version information and exit")
    print("  -d string,")
    print("  --debug string\tOutput debugging information to stderr (terminal)")
    print("             " + tabs + "string, ALL = all debug text printed.  Any other string will")
    print("             " + tabs + "print only those texts containing 'string'")
    print("  -b, --backend [portage, pkgcore, dbus]  select one of the backends")
    print("  -p, --pkgcore" + tabs + "Use the pkgcore (aka portage-ng, portage-3) code")

def import_error(e):
    """print some help for a failed import and exit"""
    sys.exit("*** Error loading porthole modules!\n"
             "*** If you are running a local (not installed in python's site-packages) version,\n"
             "*** please use the '--local' or '-l' flag.\n"
             "*** Otherwise, verify that porthole, portage, PyGObject and GTK 3 are installed\n"
             "*** for this version of python.\n"
             "Your sys.path: %s\n"
             "Your sys.version: %s\n"
             "Original exception was: %s: %s" % (sys.path, sys.version, type(e).__name__, e))

def writable_dir(system_dir, name):
    """returns system_dir if it is usable (it is created if needed), or else
       a directory with that name in the user's ~/.porthole directory"""
    user_dir = os.path.join(os.path.expanduser("~"), ".porthole")
    for path in (system_dir, os.path.join(user_dir, name)):
        try:
            if path != system_dir:  # other users have no business there
                os.makedirs(user_dir, 0o700, exist_ok=True)
            os.makedirs(path, exist_ok=True)
        except OSError as e:
            error = e
            continue
        if os.access(path, os.W_OK):
            break
    else:
        print("Failed to create %s: %s" % (path, error), file=sys.stderr)
    return path

def set_locale():
    """set up the translations for both the python code and the glade files"""
    try:
        locale.setlocale(locale.LC_ALL, '')
    except locale.Error as e:
        print("Porthole: can not set the locale: %s" % e, file=sys.stderr)
    gettext.bindtextdomain(APP, i18n_DIR)
    gettext.textdomain(APP)
    if hasattr(locale, 'bindtextdomain'):  # used by Gtk.Builder
        locale.bindtextdomain(APP, i18n_DIR)
        if hasattr(locale, 'bind_textdomain_codeset'):
            locale.bind_textdomain_codeset(APP, 'UTF-8')

def main(argv=None):
    """start the porthole frontend"""
    if argv is None:
        argv = sys.argv[1:]
    try:
        opts, args = getopt(argv, 'lvd:b:hp', ["local", "version", "debug=", "backend=", "help", "pkgcore"])
    except GetoptError as e:
        print(e.msg, file=sys.stderr)
        usage()
        return 1
    backend = "portage"
    run_local = False
    for opt, arg in opts:
        if opt in ("-h", "--help"):
            usage()
            return 0
        elif opt in ("-v", "--version"):
            from porthole.version import version
            print("Porthole " + version)
            return 0
        elif opt in ("-l", "--local"):
            run_local = True
        elif opt in ("-p", "--pkgcore"):
            backend = "pkgcore"
        elif opt in ("-b", "--backend"):
            backend = arg
        elif opt in ("-d", "--debug"):
            from porthole.utils import debug
            debug.set_debug(True)
            debug.debug_target = arg
    if backend not in CHOICES:
        print("Unknown backend: '%s'" % backend, file=sys.stderr)
        usage()
        return 1
    if backend != "portage":
        print("The '%s' backend is not available, portage is the only working one." % backend, file=sys.stderr)
        return 1

    # this must be done before any of the modules with translated constants are imported
    set_locale()
    try:
        import gi
        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        gi.require_version('GdkPixbuf', '2.0')
        gi.require_version('Pango', '1.0')
        from gi.repository import GdkPixbuf, GLib, Gtk
        if not Gtk.init_check(None)[0]:
            print("Porthole: can not open the display.", file=sys.stderr)
            return 1

        from porthole import config
        from porthole.config import preferences
        # load prefs
        config.Prefs = preferences.PortholePreferences([
            ["DATA_PATH", DATA_PATH],
            ["APP", APP],
            ["i18n_DIR", i18n_DIR],
            ["RUN_LOCAL", run_local],
            ["LOG_FILE_DIR", writable_dir(LOG_FILE_DIR, "log")],
            ["DB_FILE_DIR", writable_dir(DB_FILE_DIR, "db")],
            ["PORTAGE", CHOICES[backend]]
        ])
        from porthole.mainwindow import MainWindow
        from porthole.utils import debug
    except (ImportError, ValueError) as e:  # gi raises a ValueError for a missing namespace
        import_error(e)

    debug.dprint("PORTHOLE: process id = %d ****************" % os.getpid())
    # setup our app icon
    GLib.set_prgname(APP)
    Gtk.Window.set_default_icon_list([GdkPixbuf.Pixbuf.new_from_file(DATA_PATH + "pixmaps/porthole-icon.png")])
    # load config info
    config.Config.set_path(DATA_PATH)
    config.Config.load()
    # create the main window
    myapp = MainWindow()  # noqa: F841 -- keep a reference to it
    # start the program loop
    Gtk.main()
    # save the prefs to disk for next time
    config.Prefs.save()
    return 0
