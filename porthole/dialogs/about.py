#!/usr/bin/env python3

'''
    Porthole About Dialog
    Shows information about Porthole

    Copyright (C) 2003 - 2008 Fredrik Arnerup and Daniel G. Taylor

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


from gettext import gettext as _

from porthole import config
from porthole.backends import portage_lib
from porthole.loaders.loaders import get_textfile, load_web_page
from porthole.utils import debug
from porthole.utils.glade import load_glade
from porthole.version import copyright, version

HOMEPAGE = "https://github.com/abdonmorales/porthole"

class AboutDialog:
    """Class to hold about dialog and functionality."""

    def __init__(self):
        # setup glade
        self.wtree = load_glade("about.glade", "about_dialog")
        # register callbacks
        callbacks = {"on_ok_clicked" : self.ok_clicked,
                     "on_homepage_clicked" : self.homepage_clicked}
        self.wtree.connect_signals(callbacks)
        self.wtree.get_object('porthole-about-img').set_from_file(config.Prefs.DATA_PATH + "pixmaps/porthole-about.png")
        self.copyright = self.wtree.get_object('copyright_label')
        self.copyright.set_label(copyright)
        self.authorview = self.wtree.get_object('authorview')
        self.licenseview = self.wtree.get_object('licenseview')
        # the last one is porthole's own copy
        self.show_file(self.licenseview, portage_lib.settings.portdir + "/licenses/GPL-2", config.Prefs.COPYING)
        self.show_file(self.authorview, config.Prefs.AUTHORS)
        window = self.wtree.get_object("about_dialog")
        window.set_title(_("About Porthole %s") % version)
        debug.dprint("ABOUT: Showing About dialog")

    def show_file(self, view, *filenames):
        """Show the first of the files that can be read"""
        for filename in filenames:
            try:
                view.get_buffer().set_text(get_textfile(filename))
                return
            except OSError as e:
                debug.dprint("ABOUT: show_file(); %s" % e)

    def ok_clicked(self, widget):
        """Get rid of the about dialog!"""
        self.wtree.get_object("about_dialog").destroy()

    def homepage_clicked(self, widget):
        """Open Porthole's Homepage!"""
        load_web_page(HOMEPAGE)
