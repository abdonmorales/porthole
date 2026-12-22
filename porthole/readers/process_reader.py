#!/usr/bin/env python3

'''
    Porthole  ProcessOutputReader Class
    It watches a processes output and records it for another process to use

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor,
    Brian Dolbec, Tommy Iorns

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

import codecs
import errno
import os
import pty
import re
import select
import subprocess
import termios
import threading
import time

from porthole.utils import debug

# the password prompts of sudo, doas, pkexec and su
PASSWORD_PROMPT = re.compile(r"(^|.*\s)password( for \S+)?: ?$", re.IGNORECASE)

# the programs that ask for them, as in /proc/<pid>/comm (15 characters)
PASSWORD_TOOLS = ("sudo", "sudo-rs", "doas", "su", "pkexec")
POLKIT_HELPER = "polkit-agent-he"

# do not get too far ahead of the GUI
FILE_CHUNK = 8192
MAX_PENDING = 65536


def spawn(command, env):
    """run command, a string, in a shell with a new pseudo terminal
       returns a (process, file descriptor of the terminal) tuple"""
    master, slave = pty.openpty()
    try:
        # The shell is a session leader without a controlling terminal, so the
        # first terminal that it opens becomes that. sudo and others need it.
        # Not using pty.fork() for it, since it is not safe to run python code
        # in the child of a multi-threaded process.
        process = subprocess.Popen(
            ["/bin/sh", "-c", 'exec <"$1" >"$1" 2>&1; exec /bin/sh -c "$2"', "sh", os.ttyname(slave), command],
            env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)
    return process, master


def read_processes(proc="/proc"):
    """returns {pid: (parent pid, name, real uid, effective uid)} for all processes"""
    processes = {}
    for pid in filter(str.isdigit, os.listdir(proc)):
        try:
            with open(os.path.join(proc, pid, "status"), encoding='utf-8', errors='replace') as f:
                fields = dict(line.rstrip('\n').split(':\t', 1) for line in f if ':\t' in line)
            ruid, euid = fields["Uid"].split()[:2]
            processes[int(pid)] = (int(fields["PPid"]), fields["Name"], int(ruid), int(euid))
        except (OSError, KeyError, ValueError):  # it is gone, or /proc hides it
            continue
    return processes

def password_tool_waiting(pid, processes, uid):
    """returns True if one of the PASSWORD_TOOLS was started by the process,
       and has not started the command that it has to run as another user yet"""
    todo = [pid]
    while todo:
        pid = todo.pop()
        name, ruid, euid = processes[pid][1:]
        children = [child for child, info in processes.items() if info[0] == pid]
        if name in PASSWORD_TOOLS and euid == 0:
            # pkexec has a helper that checks the password. Any other child is the
            # command, or the second sudo process that sudo runs the command from.
            if all(name == "pkexec" and processes[child][1] == POLKIT_HELPER for child in children):
                return True
        elif ruid == euid == uid:
            todo += children
        # else it is a command that already runs as another user, do not trust
        # anything that it starts
    return False

def asks_for_password(process, fd):
    """returns True if it is really sudo or a similar program that waits for a
       password in the terminal. The output alone does not say that: anything
       that a package prints while it is built is shown in the terminal too, and
       it must not get the password of the user by printing a prompt."""
    try:
        attributes = termios.tcgetattr(fd)
    except (OSError, termios.error):
        return False
    if attributes[3] & termios.ECHO:  # it would be shown
        return False
    processes = read_processes()
    if process.pid in processes:
        return password_tool_waiting(process.pid, processes, os.getuid())
    # /proc hides the processes of other users (hidepid). sudo is still in the
    # line mode when it asks, but not anymore when the command runs.
    return process.poll() is None and bool(attributes[3] & termios.ICANON)


class ProcessOutputReader(threading.Thread):
    """ Reads output from processes """
    def __init__(self, dispatcher, dprint_output = ''):
        """ Initialize """
        # quit even if this thread is still running
        threading.Thread.__init__(self, daemon=True)
        # called after a process finished and all of its output was read
        self.dispatcher = dispatcher
        # called when the process asks for a password
        self.password_callback = None
        # set by start_process()
        self.process_running = False
        self.process = None
        self.fd = None
        self.exit_status = None
        # set by start_file()
        self.file_input = False
        self.f = None
        # string to store input from process
        self.string = ""
        # protects string and fd from simultaneous accesses
        self.lock = threading.Lock()
        self.record_output = True
        self.dprint_output = dprint_output
        self.dprint_string = ''
        self.die = False
        self.wakeup = threading.Event()

    def start_process(self, process, fd):
        """read the output of a process that was started with spawn()"""
        self.process = process
        self.fd = fd
        self.exit_status = None
        self.process_running = True
        self.wakeup.set()

    def start_file(self, f):
        """read from f, an open text file"""
        self.f = f
        self.file_input = True
        self.wakeup.set()

    def take_string(self):
        """returns the output that was read since the last call"""
        with self.lock:
            string, self.string = self.string, ""
        return string

    def write(self, text):
        """send text to the process, returns True if successful"""
        with self.lock:
            if self.fd is None:
                return False
            try:
                os.write(self.fd, text.encode('utf-8', 'replace'))
            except OSError as e:
                debug.dprint("PROCESS_READER: write(); OSError: %s" % e)
                return False
        return True

    def waiting_for_password(self):
        """returns True if the process can be trusted with a password"""
        with self.lock:
            return self.fd is not None and asks_for_password(self.process, self.fd)

    def close(self):
        """close the terminal, a process that still runs gets a hangup signal"""
        with self.lock:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None

    def run(self):
        """ Watch for process output """
        debug.dprint("PROCESS_READER: ProcessOutputReader(); process id = %d" % os.getpid())
        while not self.die:
            if self.process_running:
                self.read_process()
            elif self.file_input:
                self.read_file()
            else:
                self.wakeup.wait(0.5)
                self.wakeup.clear()
        self.close()

    def read_process(self):
        """read the output of the process until it finishes"""
        decoder = codecs.getincrementaldecoder('utf-8')('replace')
        line = ''
        while not self.die:
            if len(self.string) > MAX_PENDING:
                time.sleep(0.05)
                continue
            # use a timeout to be able to notice that we have to die
            if not select.select([self.fd], [], [], 0.25)[0]:
                if self.process.poll() is not None:
                    # A program that it left in the background may still have
                    # the terminal open, do not wait for that one.
                    break
                if self.password_callback and PASSWORD_PROMPT.match(line) and self.waiting_for_password():
                    line = ''
                    self.password_callback()
                continue
            try:
                data = os.read(self.fd, 4096)
            except OSError as e:
                if e.errno != errno.EIO:  # i/o error = the process closed the terminal
                    debug.dprint("PROCESS_READER: ProcessOutputReader: .fd OSError: %s" % e)
                break
            if not data:
                break
            text = decoder.decode(data)
            self.add_string(text)
            line = re.split('[\r\n]', line + text)[-1][-FILE_CHUNK:]
        if self.die:
            return
        self.close()
        self.exit_status = self.process.wait()
        debug.dprint("PROCESS_READER: process finished, status %s" % self.exit_status)
        self.process_running = False
        self.dispatcher()

    def read_file(self):
        """read the file until its end"""
        while self.file_input and not self.die:
            if len(self.string) > MAX_PENDING:
                time.sleep(0.05)
                continue
            try:
                text = self.f.read(FILE_CHUNK)
            except (OSError, ValueError) as e:  # ValueError = the file was closed
                debug.dprint("PROCESS_READER: ProcessOutputReader: .f error: %s" % e)
                break
            if not text:
                break
            self.add_string(text)
        self.file_input = False

    def add_string(self, text):
        """store the output"""
        if self.record_output:
            with self.lock:
                self.string += text
        if self.dprint_output:
            lines = (self.dprint_string + text).split('\n')
            self.dprint_string = lines.pop()
            for line in lines:
                debug.dprint(self.dprint_output + line)
