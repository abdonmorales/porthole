#!/usr/bin/env python3

"""
    Porthole changelog loader
    Shows the changes that were made to a package in the ebuild repository

    Copyright (C) 2026 Abdon Morales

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

import os
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ElementTree
from gettext import gettext as _
from http.client import HTTPException
from urllib.parse import quote

from gi.repository import GLib

from porthole.backends import portage_lib
from porthole.backends.metadata import check_xml
from porthole.loaders.loaders import get_textfile, limit_tabs
from porthole.utils import debug
from porthole.utils.dispatcher import Dispatcher
from porthole.version import version

# The Gentoo repository does not have ChangeLog files anymore. The changes are
# in its git repository, which most systems do not have since they use rsync or
# a git clone without the history.
FEED_URL = "https://gitweb.gentoo.org/repo/gentoo.git/atom/%s?h=master"
LOG_URL = "https://gitweb.gentoo.org/repo/gentoo.git/log/%s"
ATOM = "{http://www.w3.org/2005/Atom}"
TIMEOUT = 20  # seconds
MAX_SIZE = 2 ** 20  # bytes
GIT_COMMITS = 50
# A clone can leave out a part of the history, git downloads that when it needs it.
# The configuration of the repository decides how, and that can be any program.
# It belongs to the overlay, so looking at the changes must not do this.
GIT_ENVIRONMENT = {
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_ALLOW_PROTOCOL": "",  # for git versions that do not know the other one
    "GIT_TERMINAL_PROMPT": "0",
}
# wait before downloading, the user could be browsing through the packages
DELAY = 400  # milliseconds


class ChangelogLoader:
    """Loads the changelog of a package into a text buffer"""

    def __init__(self, view):
        self.view = view
        self.package_name = None
        # what was downloaded, {package name: text}
        self.cache = {}

    def clear(self):
        self.package_name = None
        self.view.set_text('')

    def load(self, package):
        """show the changelog, it can take some time until it is there"""
        self.package_name = name = package.full_name
        path = portage_lib.get_package_file(name, "ChangeLog")
        if path:
            try:
                self.view.set_text(get_textfile(path) or _("%s is Empty") % "ChangeLog")
                return
            except OSError as e:
                debug.dprint("CHANGELOG: load(); %s" % e)
        if name in self.cache:
            self.view.set_text(self.cache[name])
            return
        # the main ebuild repository, or an overlay
        repository = portage_lib.get_overlay(package.get_default_ebuild() or package.get_latest_ebuild() or '')
        if not repository:
            self.view.set_text(_("%s Not Available") % _("Changelog"))
            return
        self.view.set_text(_("Loading the changelog..."))
        GLib.timeout_add(DELAY, self.start, name, repository, portage_lib.get_overlay_name(repository) == "gentoo")

    def start(self, name, repository, is_gentoo):
        if name == self.package_name:
            threading.Thread(target=self.run, args=(name, repository, is_gentoo, Dispatcher(self.show)),
                             daemon=True).start()
        return False

    def run(self, name, repository, is_gentoo, callback):
        """get the changes, this runs in a thread"""
        text = read_git_log(repository, name)
        okay = bool(text)
        if not text and is_gentoo:
            try:
                text = parse_feed(download(FEED_URL % quote(name)))
                okay = True
            except (OSError, ValueError, HTTPException, ElementTree.ParseError) as e:
                debug.dprint("CHANGELOG: run(); %s: %s" % (type(e).__name__, e))
                text = _("The changelog could not be downloaded: %s") % e
            text += "\n\n" + _("All changes: %s") % (LOG_URL % quote(name))
        callback(name, limit_tabs(text) or _("%s Not Available") % _("Changelog"), okay)

    def show(self, name, text, okay):
        if okay:
            self.cache[name] = text
        if name == self.package_name:  # it is still selected
            self.view.set_text(text)


def format_change(date, author, message):
    """returns the text for a change, like the ChangeLog files had it"""
    lines = message.strip().splitlines()
    return "  %s; %s:\n%s" % (date, author, "\n".join(("  " + line).rstrip() for line in lines))

def run_git(repository, *args):
    """returns the output of a git command, or the first part of it if it is
       larger than MAX_SIZE. A commit message can be as large as a disk"""
    with subprocess.Popen(["git", "-C", repository, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env={**os.environ, **GIT_ENVIRONMENT}) as process:
        timer = threading.Timer(TIMEOUT, process.kill)
        timer.start()
        try:
            output = process.stdout.read(MAX_SIZE)
            process.stdout.close()  # git stops if it has more
            status = process.wait()
        finally:
            timer.cancel()
    if status and len(output) < MAX_SIZE:
        raise subprocess.CalledProcessError(status, "git")
    return output.decode("utf-8", "replace")

def read_git_log(repository, name):
    """returns the changes from the git repository that has the package, or an
       empty string if there is no repository or if it does not have the history"""
    if not os.path.exists(os.path.join(repository, ".git")) or not shutil.which("git"):
        return ''
    try:
        if run_git(repository, "rev-parse", "--is-shallow-repository").strip() != "false":
            return ''
        log = run_git(repository, "log", "--no-show-signature", "-n%d" % GIT_COMMITS, "--date=short",
                      "--format=%ad%x1f%an%x1f%B%x1e", "--", name)
    except (OSError, subprocess.SubprocessError) as e:
        debug.dprint("CHANGELOG: read_git_log(); %s" % e)
        return ''
    entries = [entry.strip("\n").split("\x1f", 2) for entry in log.split("\x1e")]
    # a message can have these characters too, leave out what is after it
    return "\n\n".join(format_change(*entry) for entry in entries if len(entry) == 3)

def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Porthole/" + version})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        data = response.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise ValueError(_("too much data"))
    return data

def parse_feed(data):
    """returns the changes in an atom feed of the git repository"""
    check_xml(data)
    changes = []
    for entry in ElementTree.fromstring(data).iter(ATOM + "entry"):
        title = entry.findtext(ATOM + "title", "")
        content = "\n".join(e.text or "" for e in entry.iter(ATOM + "content") if e.get("type") == "text")
        changes.append(format_change(entry.findtext(ATOM + "published", "")[:10],
                                     entry.findtext(ATOM + "author/" + ATOM + "name", ""),
                                     title + "\n\n" + content.strip()))
    return "\n\n".join(changes) or _("There are no changes.")
