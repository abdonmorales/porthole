#!/usr/bin/env python3

"""
    Package Database
    A database of Gentoo's Portage tree

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor,
    Wm. F. Wheeler, Brian Dolbec, Tommy Iorns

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

import json
import os
import tempfile

from gi.repository import GLib

from porthole import backends, config
from porthole.backends.utilities import get_sync_info
from porthole.db.dbbase import DBBase
from porthole.db.dbreader import DatabaseReader
from porthole.readers.descriptions import DescriptionReader
from porthole.utils import debug
from porthole.utils.dispatcher import Dispatcher

portage_lib = backends.portage_lib

# version of the format of the saved descriptions
DB_VERSION = 1

class Database(DBBase):
    def __init__(self):
        DBBase.__init__(self)
        self.descriptions = {}
        self.desc_loaded = False
        self.desc_reloaded = False
        self.db_thread_running = False
        self.db_init_waiting = False
        self.db_init_new_sync = False
        self.db_thread = None
        self.callback = None
        self.desc_callback = None
        self.desc_thread = None
        self.desc_thread_running = False
        self._DBFile = os.path.join(config.Prefs.DB_FILE_DIR, "descriptions.json")
        self.valid_sync = False #used for auto-reload disabling
        self.db_init()

    def get_package(self, full_name):
        """Get a Package object based on full name."""
        category, sep, name = full_name.partition('/')
        package = self.categories.get(category, {}).get(name)
        if package is None and category != 'virtual':
            debug.dprint("DATABASE: get_package(); package not found for: " + full_name)
        return package

    def save(self):
        """saves the descriptions to a file"""
        sync_time, self.valid_sync = get_sync_info()
        if not (self.valid_sync and self.desc_reloaded):
            return
        debug.dprint("DATABASE: save(); saving the descriptions to file: " + self._DBFile)
        data = {'version': DB_VERSION, 'sync_date': sync_time, 'descriptions': self.descriptions}
        try:
            # a name that nobody can guess, to not write to a link of another user
            fd, tempname = tempfile.mkstemp(prefix="descriptions-", dir=os.path.dirname(self._DBFile))
            try:
                with os.fdopen(fd, "w", encoding='utf-8') as f:
                    json.dump(data, f)
                os.chmod(tempname, 0o644)
                os.replace(tempname, self._DBFile)
            except BaseException:
                os.unlink(tempname)
                raise
        except OSError as e:
            # they are only saved to search faster the next time
            debug.dprint("DATABASE: save(); failed to save the descriptions: %s" % e)

    def load(self):
        """restores the descriptions from a file, returns True if successful"""
        debug.dprint("DATABASE: load() loading the descriptions from file: " + self._DBFile)
        current, self.valid_sync = get_sync_info()
        if not self.valid_sync:
            debug.dprint("DATABASE: load(); Current portage tree did Not return a valid sync timestamp, not loading descriptions from the saved file" )
            return False
        try:
            with open(self._DBFile, encoding='utf-8') as f:
                data = json.load(f)
            if data['version'] != DB_VERSION or data['sync_date'] != current:
                debug.dprint("DATABASE: load(); the saved descriptions are out of date")
                return False
            self.descriptions = dict(data['descriptions'])
        except (OSError, ValueError, KeyError, TypeError) as e:
            debug.dprint("DATABASE: load(); failed to load the descriptions: %s" % e)
            return False
        self.desc_loaded = True
        return True

    def set_callback(self, callback):
        self.callback = callback

    def db_init(self, new_sync = False):
        if self.db_thread_running:
            self.db_thread_cancell()
            # set the init is waiting flag
            self.db_init_waiting = True
            self.db_init_new_sync = new_sync
        else:
            self.db_thread_running = True
            self.db_thread = DatabaseReader(Dispatcher(self.db_update))
            self.db_thread.start()
            self.db_init_new_sync = False
            if new_sync:
                # force a reload
                self.desc_loaded = False

    def db_update(self, args):# extra args for dispatcher callback
        """Update the callback to the number of packages read."""
        #debug.dprint("DB: db_update()")
        #args ["nodecount", "allnodes_length","done"]
        if args["done"] == False:
            if self.callback:
                self.callback(args)
        else: # db_thread is done
            self.db_thread.join()
            self.db_thread_running = False
            debug.dprint("DATABASE: db_update(); db_thread is done...")
            if not self.db_thread.cancelled:
                args['db_thread_error'] = self.db_thread.error
                if not self.db_thread.error:
                    db = self.db_thread.get_db()
                    self.categories = db.categories
                    self.list = db.list
                    self.installed = db.installed
                    self.installed_count = db.installed_count
                    self.pkg_count = db.pkg_count
                    self.installed_pkg_count = db.installed_pkg_count
                    self.deprecated_list = db.deprecated_list
                    debug.dprint("DATABASE: db_update(); db is updated")
                    self.load_descriptions()
                if self.callback:
                    self.callback(args)
        if self.db_init_waiting:
            self.db_init_waiting = False
            self.db_init(self.db_init_new_sync)

    def load_descriptions(self):
        """load the descriptions from the saved file, or else from the
           package tree in a thread"""
        if self.desc_loaded or self.desc_thread_running:
            return
        if not self.load():
            self.desc_thread = DescriptionReader(self.list)
            self.desc_thread_running = True
            self.desc_thread.start()
            GLib.timeout_add(100, self.desc_thread_update)

    def cancell_desc_update(self):
        if self.desc_thread_running:
            # desc_thread_update() does the rest
            self.desc_thread.please_die()

    def set_desc_callback(self, callback):
        self.desc_callback = callback

    def desc_thread_update(self):
        """ Update status of description loading process """
        thread = self.desc_thread
        # it is not done if an unexpected error stopped it
        finished = not thread.is_alive()
        if finished and not thread.done:
            thread.cancelled = True
        # gather  the callback data
        args = {'cancelled': thread.cancelled, 'done': finished, 'count': thread.count}
        if finished:
            thread.join()
            self.desc_thread_running = False
            if not thread.cancelled:
                self.descriptions = thread.descriptions
                self.desc_loaded = True
                self.desc_reloaded = True
                self.save()
        if self.desc_callback:
            self.desc_callback(args)
        return not finished

    def db_thread_cancell(self):
        if self.db_thread_running:
            self.db_thread.please_die()
