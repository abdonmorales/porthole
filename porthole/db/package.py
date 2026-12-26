#!/usr/bin/env python3

'''
    Porthole Package class
    Basic data structure and direct support functions for a gentoo package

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

from gettext import gettext as _

from porthole import backends
from porthole.backends.version_sort import ver_sort
from porthole.utils import debug

portage_lib = backends.portage_lib

REFRESH = True

class Package:
    """An entry in the package database"""

    def __init__(self, full_name):
        self.full_name = full_name
        self.latest_ebuild = None
        self.hard_masked = None
        self.hard_masked_nocheck = None
        self.best_ebuild = None
        self.installed_ebuilds = None
        self.name = None
        self.category = None
        self.properties = {}
        self.upgradable = None
        self.dep_upgradable = None

        self.latest_installed = None
        self.size = None
        self.in_world = full_name in portage_lib.settings.get_world()
        self.is_checked = False
        self.deprecated = False

    def in_list(self, list=None):
        """returns True/False if the package is listed in the list"""
        if self.full_name == _("None"):
            return False
        if list == "World":
            return self.in_world
        elif list == "Dependencies":
            #  redundant I know, but this method leaves room for adding an "Orphaned"  listing next
            return not self.in_world
        elif list:
            return self.full_name in list
        return False


    def forget_info(self):
        """Forget what was read from the ebuilds, it is read again when it is needed"""
        self.properties = {}
        self.latest_ebuild = self.best_ebuild = self.hard_masked = self.hard_masked_nocheck = None
        self.size = self.upgradable = self.dep_upgradable = None

    def update_info(self):
        """Update the package info"""
        if self.full_name == _("None"):
            return
        self.properties = {}
        self.latest_ebuild = self.hard_masked = self.hard_masked_nocheck = None
        self.size = self.dep_upgradable = None
        self.is_upgradable(REFRESH)
        self.in_world = self.full_name in portage_lib.settings.get_world()

    def get_installed(self, refresh = False):
        """Returns a list of all installed ebuilds."""
        if self.full_name == _("None"):
            return []
        if self.installed_ebuilds == None or refresh:
            self.installed_ebuilds = portage_lib.get_installed(self.full_name)
        return self.installed_ebuilds

    def get_name(self):
        """Return name portion of a package"""
        if self.full_name == _("None"):
            return self.full_name
        if self.name == None:
            self.name = portage_lib.get_name(self.full_name)
        return self.name

    def get_category(self):
        """Return category portion of a package"""
        if self.full_name == _("None"):
            return ''
        if self.category == None:
            self.category = portage_lib.get_category(self.full_name)
        return self.category

    def get_latest_ebuild(self, include_masked = False):
        """Return latest ebuild of a package"""
        # Note: this is slow, see get_versions()
        # Note: doesn't return hard-masked packages by default, unless in package.unmask
        # unstable packages however ARE returned. To return the best version for a system,
        # taking into account keywords and masking, use get_best_ebuild().
        if self.full_name == _("None"):
            return ''
        vers = self.get_versions()[:] # make a copy in case it is a pointer
        if include_masked:
            return portage_lib.best(vers)
        if self.latest_ebuild == None:
            for m in self.get_hard_masked(check_unmask = True):
                while m in vers:
                    vers.remove(m)
            self.latest_ebuild = portage_lib.best(vers)
        return self.latest_ebuild

    def get_best_ebuild(self, refresh = False):
        """Return best visible ebuild (taking account of package.keywords, .mask and .unmask.
        If all ebuilds are masked for your architecture, returns ''."""
        if self.full_name == _("None"):
            return ''
        if self.best_ebuild == None or refresh:
            self.best_ebuild = portage_lib.get_best_ebuild(self.full_name)
        return self.best_ebuild

    def get_best_dep_ebuild(self, refresh = False):
        """Return best visible ebuild (taking account of package.keywords, .mask and .unmask.
        If all ebuilds are masked for your architecture, returns ''."""
        if self.full_name == _("None"):
            return ''
        dep = self.get_dep_atom()
        if self.best_ebuild == None or refresh:
            best, keyworded, hardmasked = portage_lib.get_dep_ebuild(dep)
            self.best_ebuild = best
        return self.best_ebuild

    def get_default_ebuild(self):
        if self.full_name == _("None"):
            return ''
        return (self.get_best_ebuild() or
                self.get_latest_ebuild() or
                self.get_latest_ebuild(include_masked = True) or
                self.get_latest_installed())

    def get_size(self, ebuild = None):
        """Return the download size of the ebuild, default is the one that
        get_default_ebuild() returns"""
        if self.full_name == _("None"):
            return ''
        if ebuild:
            return portage_lib.get_size(ebuild)
        if not self.size:
            ebuild = self.get_default_ebuild()
            self.size = portage_lib.get_size(ebuild) if ebuild else ''
        return self.size

    def get_latest_installed(self, refresh = False):
        if self.full_name == _("None"):
            return ''
        if self.latest_installed == None or refresh:
            installed_ebuilds = self.get_installed(refresh )
            self.latest_installed = ver_sort(installed_ebuilds)[-1] if installed_ebuilds else ''
        return self.latest_installed

    def get_description(self):
        return self.get_properties().description

    def get_metadata(self):
        """Get a package's metadata, if there is any"""
        if self.full_name == _("None"):
            return None
        return portage_lib.get_metadata(self.full_name)

    def get_properties(self, specific_ebuild = None):
        """ Returns properties of specific ebuild.
            If no ebuild specified, get latest ebuild. """
        if self.full_name == _("None"):
            return portage_lib.get_properties('')
        if specific_ebuild == None:
            ebuild = self.get_default_ebuild()
            if not ebuild:
                debug.dprint("PACKAGE; get_properties(): No ebuild found for %s!" % self.full_name)
        else:
            ebuild = specific_ebuild
        if ebuild not in self.properties:
            self.properties[ebuild] = portage_lib.get_properties(ebuild)
        return self.properties[ebuild]

    def get_versions(self, include_masked = True):
        """Returns all available ebuilds for the package"""
        if self.full_name == _("None"):
            return []
        # Note: this is slow, especially when include_masked is false
        return portage_lib.get_versions(self.full_name, include_masked)

    def get_hard_masked(self, check_unmask = False):
        """Returns all versions hard masked by package.mask.
        if check_unmask is True, it excludes packages in package.unmask"""
        if self.full_name == _("None"):
            return []
        if self.hard_masked_nocheck == None:
            self.hard_masked_nocheck, self.hard_masked = portage_lib.get_hard_masked(self.full_name)
        if check_unmask: return self.hard_masked
        else: return self.hard_masked_nocheck


    def is_upgradable(self, refresh = False):
        """Indicates whether an unmasked upgrade/downgrade is available.
        If portage wants to upgrade the package, returns 1.
        If portage wants to downgrade the package, returns -1.
        Else, returns 0.
        """
        if self.full_name == _("None"):
            return 0
        if self.upgradable == None or refresh:
            best = self.get_best_ebuild(refresh)
            installed = self.get_latest_installed(refresh)
            if not best or not installed:
                self.upgradable = 0
                return self.upgradable
            better = portage_lib.best([best,installed])
            if best == installed:
                self.upgradable = 0
            elif better == best:
                self.upgradable = 1
            elif better == installed:
                self.upgradable = -1
        return self.upgradable

    def is_dep_upgradable(self, refresh = False, dep = None):
        """Indicates whether an unmasked upgrade/downgrade is available.
        If portage wants to upgrade the package, returns 1.
        If portage wants to downgrade the package, returns -1.
        Else, returns 0.
        """
        if self.full_name == _("None"):
            return 0
        if dep == None:
            dep = self.get_dep_atom()
        if self.dep_upgradable == None or refresh:
            best, keyworded, hardmasked = portage_lib.get_dep_ebuild(dep)
            installed = self.get_latest_installed(refresh)
            if not best or not installed:
                self.dep_upgradable = 0
                return self.dep_upgradable
            better = portage_lib.best([best,installed])
            if best == installed:
                self.dep_upgradable = 0
            elif better == best:
                self.dep_upgradable = 1
            elif better == installed:
                self.dep_upgradable = -1
        return self.dep_upgradable

    def get_dep_atom(self):
        """return the atom for the package from the user's sets, or else its name"""
        from porthole.db import userconfigs  # avoid a circular import problem
        atoms = userconfigs.get_atom('SETS',self.full_name)
        if atoms != []:
            # use the last one in the list
            return atoms[-1].acpv()
        else: #
            return self.full_name

