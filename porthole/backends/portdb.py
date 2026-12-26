#!/usr/bin/env python3

"""
    Porthole LimitedPortdb
    Portage's database of the available ebuilds, with limits

    Copyright (C) 2003 - 2009 Fredrik Arnerup, Brian Dolbec,
    Daniel G. Taylor, Tommy Iorns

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

    -------------------------------------------------------------------------
    Portage reads all of an ebuild and of its cache, and if there is no valid
    cache then it runs the ebuild to get its metadata. It waits for that for as
    long as it takes. So one ebuild of an overlay that is a link to /dev/zero, or
    that has an endless loop, is enough to fill the memory or to block a program.
    Emerge can be interrupted then, but Porthole would have to be killed.
"""

import atexit
import configparser
import os
import resource
import signal
import stat
import sys
import threading
import time
from gettext import gettext as _

from _emerge.EbuildMetadataPhase import EbuildMetadataPhase
from portage.const import GLOBAL_CONFIG_PATH, USER_CONFIG_PATH
from portage.dbapi import porttree
from portage.exception import PortageException, PortageKeyError
from portage.package.ebuild.config import config
from portage.versions import cpv_getkey

from porthole.readers.process_reader import read_processes
from porthole.utils import debug, utils

# do not read a file of a package that is larger than this (bytes). The largest
# one in the Gentoo repository is a Manifest with 2.2 MB
MAX_FILE_SIZE = 8 * 2 ** 20

# How long an ebuild may run, in seconds. It normally needs less than one, but the
# computer can be busy. It is halved each time that an ebuild of the same
# repository needs too long.
TIME_LIMIT = 30
MIN_TIME_LIMIT = 1
# the window can't react as long as it waits for one
WINDOW_TIME_LIMIT = 2
MAX_MEMORY = 2 * 2 ** 30  # bytes
MAX_METADATA = MAX_FILE_SIZE
# the profiles of the Gentoo repository have 3500 files with 3.5 MB, the largest has 0.8 MB
MAX_PROFILE_FILES = 50000
MAX_PROFILE_SIZE = 2 * 2 ** 20
MAX_PROFILES_SIZE = 8 * 2 ** 20

# seconds between two reports about the ebuilds that the window did not wait for
REPORT_INTERVAL = 5


def is_endless(path):
    """Returns True if the path is not a normal file with a normal size. It can be
       from an overlay, so it could also be a link to /dev/zero"""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_SIZE:
        return True
    # some files of the kernel are endless too, e.g. /proc/kmsg
    return info.st_size == 0 and os.path.realpath(path).startswith(("/proc/", "/sys/"))

def usable_file(path):
    """Returns True if there is such a file, and it is a normal one"""
    return os.path.exists(path) and not is_endless(path)

class RepositoryError(Exception):
    """Portage can't use a repository, e.g. it has a file that it would read forever"""

def check_repositories():
    """Portage reads the profiles of the repositories when it starts, whatever is in
       them. Raises RepositoryError if it can't do that"""
    paths = []
    for path in (GLOBAL_CONFIG_PATH, os.path.join(os.environ.get("PORTAGE_CONFIGROOT") or "/", USER_CONFIG_PATH)):
        path = os.path.join(path, "repos.conf")
        paths.append(path)
        paths += [os.path.join(directory, name) for directory, _dirs, names in os.walk(path) for name in names]
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        parser.read(path for path in paths if usable_file(path))
    except (configparser.Error, UnicodeError) as e:  # portage will complain about it
        debug.dprint("PORTDB: check_repositories(); %s" % e)
    for section in parser.sections():
        location = parser.get(section, "location", fallback="").strip()
        if location:
            check_repository(location)

def check_repository(location):
    """Raises RepositoryError if a file that portage reads has no end"""
    paths = []
    seen = set()
    for name in ("profiles", "metadata/layout.conf"):  # each one can be a file or a directory
        path = os.path.join(location, name)
        paths.append(path)
        for directory, names, files in os.walk(path, followlinks=True):
            real_directory = os.path.realpath(directory)
            if real_directory in seen:  # a link to a parent
                names.clear()
                continue
            seen.add(real_directory)
            paths += [os.path.join(directory, name) for name in files]
            if len(paths) + len(seen) > MAX_PROFILE_FILES:  # e.g. a link to /
                raise endless_file(path)
    size = 0
    for path in paths:
        if os.path.isdir(path) or not os.path.exists(path):
            continue
        file_size = os.stat(path).st_size
        if is_endless(path) or file_size > MAX_PROFILE_SIZE:
            raise endless_file(path)
        size += file_size
        if size > MAX_PROFILES_SIZE:
            raise endless_file(os.path.join(location, "profiles"))

def endless_file(path):
    """Returns the exception for the path"""
    return RepositoryError(_("Portage can't use this file of a repository, it is too large or has no end:\n%s")
                            % utils.shorten(path, 500))

def in_window():
    """Returns True if this is the thread of the window"""
    return threading.current_thread() is threading.main_thread()

def find_processes(pid, sandbox_log):
    """returns the pids of the process of an ebuild and of all that it has started.
       The path of the log is different for each one, and also known to a process
       that was left behind by its parent"""
    processes = read_processes()
    children = {}
    for child, info in processes.items():
        children.setdefault(info[0], []).append(child)
    found = {pid} & processes.keys()
    if sandbox_log:
        variable = b"SANDBOX_LOG=" + os.fsencode(sandbox_log)
        for process in processes:
            try:
                with open("/proc/%d/environ" % process, "rb") as f:
                    if variable in f.read().split(b"\0"):
                        found.add(process)
            except OSError:  # it is gone, or from another user
                continue
    todo = list(found)
    while todo:
        new = set(children.get(todo.pop(), ())) - found
        found |= new
        todo += new
    return found

def send_signal(pids, signal_number):
    for pid in pids:
        try:
            os.kill(pid, signal_number)
        except OSError as e:  # most likely it is gone
            debug.dprint("PORTDB: send_signal(); %d: %s" % (pid, e))

def kill_processes(pid, sandbox_log):
    """kill the process of an ebuild and all that it has started"""
    stopped = set()
    for attempt in range(20):
        new = find_processes(pid, sandbox_log) - stopped
        if not new:
            break
        send_signal(new, signal.SIGSTOP)  # until then they could start new ones
        stopped |= new
    send_signal(stopped, signal.SIGKILL)


class LimitedMetadataPhase(EbuildMetadataPhase):
    """Runs an ebuild to get its metadata, but not forever"""

    __slots__ = ("_timer", "_started", "_limit", "_size", "_stopped")

    null = os.open(os.devnull, os.O_WRONLY)
    # the ones that are running now
    running = set()
    lock = threading.Lock()
    exiting = False

    def _start(self):
        self._limit = self.portdb.get_time_limit(self.repo_path)
        if not self._limit:
            self.portdb.postpone(self.cpv, self.repo_path)
        if not self._limit or self.exiting:
            raise PortageKeyError(self.cpv)
        if not debug.debug:
            # what it prints would go to the terminal or the log file of the desktop
            self.fd_pipes = {1: self.null, 2: self.null}
        self._size = 0
        self._started = time.monotonic()
        with self.lock:
            self.running.add(self)
        self._timer = self.scheduler.call_later(self._limit, self._stop, "it does not end")
        super()._start()

    def _async_start_done(self, future):
        try:
            super()._async_start_done(future)
        except Exception as e:  # e.g. the disk is full, portage would wait forever
            print("!!! porthole: can't run the ebuild of %s in %s: %s: %s"
                  % (self.cpv, self.repo_path, type(e).__name__, e), file=sys.stderr)
            if getattr(self._files, "ebuild", None) is None:
                self._files = None
            self.returncode = 2
            self._unregister()
            self._async_wait()
            return
        if self.pid is not None:
            try:
                resource.prlimit(self.pid, resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
                # in case that porthole is killed
                resource.prlimit(self.pid, resource.RLIMIT_CPU, (2 * TIME_LIMIT, 2 * TIME_LIMIT))
            except (OSError, ValueError) as e:  # it has already ended, or it has a lower limit
                debug.dprint("PORTDB: _async_start_done(); '%s': %s" % (self.cpv, e))

    def _read_buf(self, fd):
        buf = super()._read_buf(fd)
        self._size += len(buf or b"")
        if buf and self._size > MAX_METADATA:
            self._stop("it has too much metadata")
            return None  # as if there is nothing more for now
        return buf

    def _stop(self, reason):
        """it has reached a limit, kill it"""
        if self.returncode is not None or self._stopped:
            return
        if self.pid is None:  # portage has not started it yet
            self._timer = self.scheduler.call_later(1, self._stop, reason)
            return
        self._stopped = True
        message = "stopping the ebuild of %s in %s, %s" % (self.cpv, self.repo_path, reason)
        debug.dprint("PORTDB: " + message)
        if self.portdb.add_timeout(self.repo_path, self._limit):
            self.portdb.postpone(self.cpv, self.repo_path)
        else:
            print("!!! porthole: " + message, file=sys.stderr)
        self._kill()
        # portage waits for the end of the output, a process that is left could still have it open
        self._timer.cancel()
        self._timer = self.scheduler.call_later(1, self._give_up)

    def _kill(self):
        if self.pid is not None:
            kill_processes(self.pid, getattr(self, "_sandbox_log", None))

    def _give_up(self):
        """do not wait for it anymore"""
        if self.returncode is None:
            self._set_returncode()
            self._async_wait()

    def _async_waitpid_cb(self, *args, **kwargs):
        super()._async_waitpid_cb(*args, **kwargs)
        if self._stopped:
            self._set_returncode()

    def _set_returncode(self):
        """1 is for an error in the ebuild, portage does not run it again. It would
           do that at once if it was killed by a signal. 2 is for an error that is not
           remembered, for the window that has not waited long enough"""
        self.returncode = 2 if in_window() else 1

    def _unregister(self):
        with self.lock:
            self.running.discard(self)
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._started is not None:
            self.portdb.add_time(time.monotonic() - self._started)
            self._started = None
        if self.deallocate_config is not None and not self.deallocate_config.done():
            self.deallocate_config.set_result(self.settings)  # portage waits for that too
        super()._unregister()

    @classmethod
    def kill_all(cls):
        """do not leave an endless ebuild behind when porthole quits"""
        cls.exiting = True
        with cls.lock:
            running = list(cls.running)
        for phase in running:
            phase._stopped = True
            phase._kill()
        # portage complains if a thread still waits for one
        end = time.monotonic() + 1
        while cls.running and time.monotonic() < end:
            time.sleep(0.01)
        if running:
            time.sleep(0.1)


class LimitedPortdb(porttree.portdbapi):
    """Portage's database of the available ebuilds, but nothing that is in an
       overlay can block porthole"""

    @classmethod
    def limit(cls, portdb, ready_callback):
        """Turn portage's database into a limited one. The callback gets the names of
           the packages if there is more known about them than before, see postpone().
           It is called from another thread"""
        portdb.__class__ = cls
        portdb.ready_callback = ready_callback
        portdb.closed = False
        portdb.thread_lock = threading.Lock()
        portdb.window_settings = portdb.__dict__.pop("doebuild_settings")
        portdb.thread_settings = threading.local()
        portdb.timeouts = {}  # {repository: number of ebuilds that needed too long}
        portdb.slow = set()  # the repositories that the window does not wait for
        portdb.waited = (0, 0)  # how long the window has waited, and until when
        portdb.postponed = []
        portdb.reported = set()
        portdb.postponed_thread = None
        for repository in portdb.repositories:
            eclasses = repository.eclass_db.eclasses
            for name in [name for name, eclass in eclasses.items() if is_endless(eclass.location)]:
                debug.dprint("PORTDB: limit(); ignoring '%s'" % eclasses[name].location)
                del eclasses[name]

    @property
    def doebuild_settings(self):
        """Portage puts the package that it works on into these settings, and does not
           expect that another thread does the same at that moment"""
        if in_window():
            return self.window_settings
        if not hasattr(self.thread_settings, "settings"):
            self.thread_settings.settings = config(clone=self.settings)
        return self.thread_settings.settings

    def close(self):
        """it is not used anymore"""
        self.closed = True

    def findname2(self, mycpv, mytree=None, myrepo=None):
        """Returns the paths of the ebuild and of its repository, ignores
           files that never end"""
        path, tree = super().findname2(mycpv, mytree, myrepo)
        if not path or self.is_usable(mycpv, path, tree):
            return path, tree
        if not mytree and not myrepo:  # another repository can have it too
            for tree in reversed(self.porttrees):
                path = super().findname2(mycpv, tree)[0]
                if path and self.is_usable(mycpv, path, tree):
                    return path, tree
        return None, 0

    def is_usable(self, cpv, path, tree):
        """Returns True if portage can read the ebuild and its cache"""
        return not (is_endless(path) or is_endless(os.path.join(tree, "metadata/md5-cache", cpv))
                    or is_endless(os.path.join(tree, "metadata/cache", cpv)))

    def get_time_limit(self, tree):
        """Returns how long an ebuild of the repository may run, or 0 if the
           window should not wait for it"""
        with self.thread_lock:
            if not in_window():
                return max(TIME_LIMIT / 2 ** self.timeouts.get(tree, 0), MIN_TIME_LIMIT)
            limit = WINDOW_TIME_LIMIT - self.get_waited()
            return limit if tree not in self.slow and limit > WINDOW_TIME_LIMIT / 10 else 0

    def get_waited(self):
        """Returns how long the window has waited for ebuilds in the last seconds"""
        waited, end = self.waited
        return max(waited - (time.monotonic() - end) / 2, 0)

    def add_time(self, seconds):
        """an ebuild has ended after that time"""
        with self.thread_lock:
            if in_window():
                self.waited = (self.get_waited() + seconds, time.monotonic())

    def add_timeout(self, tree, limit):
        """An ebuild of the repository was stopped after that time. Returns True
           if it is worth to try it again with more time"""
        with self.thread_lock:
            if in_window():
                if limit > WINDOW_TIME_LIMIT / 2:
                    self.slow.add(tree)
                return True
            self.timeouts[tree] = self.timeouts.get(tree, 0) + 1
            return False

    def postpone(self, cpv, tree):
        """run the ebuild in a thread, the window does not wait for it"""
        with self.thread_lock:
            if (cpv, tree) not in self.postponed:
                self.postponed.append((cpv, tree))
            if self.postponed_thread is None:
                self.postponed_thread = threading.Thread(target=self.run_postponed, daemon=True)
                self.postponed_thread.start()

    def run_postponed(self):
        """run the postponed ebuilds, and report which packages have more of them now"""
        ready = set()
        next_report = time.monotonic() + REPORT_INTERVAL
        while True:
            with self.thread_lock:
                # the last one is the most likely to be visible
                postponed = self.postponed[-1] if self.postponed and not self.closed else None
                if not postponed:
                    self.postponed_thread = None
            if ready and not self.closed and (not postponed or time.monotonic() > next_report):
                self.ready_callback(ready)
                ready = set()
                next_report = time.monotonic() + REPORT_INTERVAL
            if not postponed:
                return
            cpv, tree = postponed
            try:
                self.aux_get(cpv, ["EAPI"], mytree=tree)
                if postponed not in self.reported:  # do not report it again if it is not kept
                    self.reported.add(postponed)
                    ready.add(cpv_getkey(cpv))
            except (OSError, KeyError, PortageException) as e:
                debug.dprint("PORTDB: run_postponed(); '%s': %s: %s" % (cpv, type(e).__name__, e))
            with self.thread_lock:
                self.postponed.remove(postponed)


def new_metadata_phase(portdb, **kwargs):
    """portage's databases use this instead of the class"""
    phase = LimitedMetadataPhase if isinstance(portdb, LimitedPortdb) else EbuildMetadataPhase
    return phase(portdb=portdb, **kwargs)

porttree.EbuildMetadataPhase = new_metadata_phase
atexit.register(LimitedMetadataPhase.kill_all)
