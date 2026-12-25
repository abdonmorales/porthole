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
from porthole.utils.utils import split_root_prefix

# the password prompts of sudo, doas, pkexec and su
PASSWORD_PROMPT = re.compile(r"(^|.*\s)password( for \S+)?: ?$", re.IGNORECASE)

# a command that could ask for one, but not e.g. "emerge --pretend app-admin/sudo".
# That runs parts of the ebuilds as the user, and they could start sudo too.
PASSWORD_COMMAND = re.compile(r"""(^|[\s;&|(`"'])(/usr/bin/|/bin/)?(sudo|sudo-rs|doas|pkexec|su)($|[\s;&|)`"'])""")

# the programs that ask for them, as in /proc/<pid>/comm (15 characters)
PASSWORD_TOOLS = ("sudo", "sudo-rs", "doas", "su", "pkexec")
POLKIT_HELPER = "polkit-agent-he"

# the number of processes that command_started() looks at
MAX_PROCESSES = 100000

# do not get too far ahead of the GUI
FILE_CHUNK = 8192
MAX_PENDING = 65536

# seconds between two looks at the processes
CHECK_INTERVAL = 0.25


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

def password_tools(pid, processes, uid):
    """returns {pid: set of the pids of its children} for the PASSWORD_TOOLS
       that were started by the process. A tool that waits for a password has no
       children, they are the command that it runs as another user."""
    tools = {}
    todo = [pid]
    while todo:
        pid = todo.pop()
        name, ruid, euid = processes[pid][1:]
        children = {child for child, info in processes.items() if info[0] == pid}
        if name in PASSWORD_TOOLS and euid == 0:
            # pkexec has a helper that checks the password. Any other child is the
            # command, or the second sudo process that sudo runs the command from.
            tools[pid] = {child for child in children if name != "pkexec" or processes[child][1] != POLKIT_HELPER}
        elif ruid == euid == uid:
            todo += children
        # else it is a command that already runs as another user, do not trust
        # anything that it starts
    return tools

def is_hidden(pid):
    """returns True if /proc hides the process (hidepid)"""
    try:
        with open("/proc/%d/status" % pid, encoding='utf-8', errors='replace') as f:
            f.read(1)
    except OSError:
        return True
    return False

def last_pid():
    """returns the pid of the process that was started last"""
    with open("/proc/loadavg", encoding='ascii') as f:
        return int(f.read().split()[-1])

def command_started(pid):
    """returns True if the hidden process with that pid, a password tool, has
       started its command. /proc does not show the processes of other users
       with its hidepid option, but the kernel still tells which processes are
       in a session, and if they may get a signal from the user. A tool that
       asks for the password was started by the user, so that is allowed."""
    try:
        os.kill(pid, 0)
        last = last_pid()
    except (OSError, ValueError):  # the command has replaced the tool
        return True
    if not pid <= last < pid + MAX_PROCESSES:
        return True  # it is not possible to tell, so do not trust it
    for child in range(pid + 1, last + 1):
        try:
            if os.getsid(child) == pid:
                os.kill(child, 0)
        except ProcessLookupError:
            continue
        except OSError:
            return True
    return False

def asks_for_password(process, fd, trusted=False, finished=()):
    """returns True if it is really sudo or a similar program that waits for a
       password in the terminal. The output alone does not say that: anything
       that a package prints while it is built is shown in the terminal too, and
       it must not get the password of the user by printing a prompt.
       A command is trusted if it does not run anything from a package.
       finished has the pids of the tools that have already run their command."""
    try:
        attributes = termios.tcgetattr(fd)
    except (OSError, termios.error):
        return False
    if attributes[3] & termios.ECHO:  # it would be shown
        return False
    processes = read_processes()
    if process.pid in processes:
        tools = password_tools(process.pid, processes, os.getuid())
        return any(not children and tool not in finished for tool, children in tools.items())
    # /proc hides the processes of other users (hidepid). sudo is still in the
    # line mode when it asks, but not anymore when the command runs. The others
    # do not change the mode. su runs the command in a new session, so there is
    # no way to see that: the user has to type the password in the terminal.
    if process.poll() is not None:
        return False
    return trusted or (bool(attributes[3] & termios.ICANON) and split_root_prefix(process.args[-1])[0] != ''
                       and process.pid not in finished and not command_started(process.pid))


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
        # the commands do not run anything that comes from a package
        self.trusted = False
        # see check_tools()
        self.needs_check = True
        self.tools = {}
        self.finished_tools = set()
        self.next_check = 0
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
        # looking at the processes takes too long to do it for nothing
        self.needs_check = PASSWORD_COMMAND.search(process.args[-1]) is not None
        self.tools = {}
        self.finished_tools = set()
        self.next_check = 0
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
            return (self.fd is not None
                    and asks_for_password(self.process, self.fd, self.trusted, self.finished_tools))

    def check_tools(self):
        """remember which of the PASSWORD_TOOLS have started their command.
           When the command is done then the tool looks like one that still has
           to start it, until it ends too. A program that the command has left
           behind could read a password that is sent to the terminal then."""
        if self.trusted or not self.needs_check or time.monotonic() < self.next_check:
            return
        self.next_check = time.monotonic() + CHECK_INTERVAL
        pid = self.process.pid
        if pid in self.finished_tools or any(os.path.exists("/proc/%d" % tool) for tool in self.finished_tools):
            return  # it is still running
        if is_hidden(pid):
            tools = {pid: {pid} if command_started(pid) else set()}
        else:
            processes = read_processes()
            tools = password_tools(pid, processes, os.getuid()) if pid in processes else {}
            # pkexec does not start a child for the command, it is replaced by the command
            self.finished_tools.update(tool for tool in self.tools
                                       if tool in processes and processes[tool][1] not in PASSWORD_TOOLS)
        # a child that is gone the next time only was a helper of the tool
        self.finished_tools.update(tool for tool, children in tools.items() if children & self.tools.get(tool, set()))
        self.tools = tools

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
            self.check_tools()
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
