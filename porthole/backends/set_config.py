#!/usr/bin/env python3

"""
    Set_config
    A config file saving module for porthole

    Copyright (C) 2005 - 2008 Brian Dolbec, Tommy Iorns,
                            Gunnar Wrobel <wrobel@gentoo.org>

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

# This file is also run as a stand alone script by the su client to change the
# configuration files when porthole itself does not run as root.  Because of
# that it may only import modules from the standard library.

import argparse
import datetime
import os
import pwd
import re
import sys
import tempfile

version = 1.2

# set by the --debug option when running as a script
debug = False


def dprint(message):
    """Print debug message if debug is true."""
    if debug:
        print(message)

def config_dir():
    """ return portage's user config directory """
    return os.path.join(os.environ.get('PORTAGE_CONFIGROOT') or '/', 'etc', 'portage')

def chk_filename(filename):
    """ return True if filename is one of the files that this module is allowed
        to change.  It runs as root, so it must not write to any other file. """
    filename = os.path.normpath(filename)
    root = os.path.normpath(config_dir())
    if os.path.commonpath([root, os.path.abspath(filename)]) != root or not os.path.isabs(filename):
        return False
    # the first part is the name of the file or the directory for that type
    kind = os.path.relpath(filename, root).split(os.sep)[0]
    return kind in ('sets', 'make.conf') or kind.startswith('package.')

def make_conf_file(property=''):
    """ return the make.conf file that defines the property, make.conf could
        be a directory with several files """
    path = os.path.join(config_dir(), 'make.conf')
    if not os.path.isdir(path):
        return path
    files = []
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        files += [os.path.join(dirpath, f) for f in filenames if not f.startswith('.') and not f.endswith('~')]
    files.sort()
    for filename in reversed(files):  # portage uses the last definition
        if MakeConf(filename).has_property(property):
            return filename
    return files[-1] if files else os.path.join(path, 'porthole')

def header(filename):
    """creates a file creation header including:
        # filename
        # name of this program filename
        # program version
        # date & time of creation
        # username"""
    try:
        user = pwd.getpwuid(int(os.environ.get('SUDO_UID', os.getuid()))).pw_name
    except (KeyError, ValueError):
        user = str(os.getuid())
    return ["#########################################################################",
            "# $Header: %s created by Porthole's set_config.py v: %s, %s, %s Exp $"
            % (filename, version, datetime.datetime.today().strftime("%Y/%m/%d %H:%M:%S"), user),
            ""]

def get_configlines(filename):
    """gets the contents of the input filename if it exists and returns the lines as a list.
        if the file did not exist then it initializes the list with a creation header"""
    if os.path.exists(filename):
        with open(filename, encoding='utf-8', errors='surrogateescape') as configfile:
            # splitlines() also splits at characters that do not end a line for
            # portage, the rest of a comment would become an entry
            lines = configfile.read().split('\n')
            return lines if lines[-1] else lines[:-1]
    dprint("SET_CONFIG: get_configlines(); new file: %s" % filename)
    return header(filename)

def write_file(filename, text, original=None):
    """ replace the contents of the file, either completely or not at all. It
        keeps its owner and mode, or gets those of the original """
    filename = os.path.realpath(filename)  # do not replace a link by a file
    directory = os.path.dirname(filename)
    os.makedirs(directory, exist_ok=True)
    try:
        info = os.stat(original or filename)
    except FileNotFoundError:
        info = None
    fd, tempname = tempfile.mkstemp(prefix='.porthole-', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', errors='surrogateescape') as f:
            f.write(text)
            f.flush()
            if info:
                if (info.st_uid, info.st_gid) != (os.geteuid(), os.getegid()):
                    os.fchown(f.fileno(), info.st_uid, info.st_gid)
                os.fchmod(f.fileno(), info.st_mode & 0o7777)
            else:
                os.fchmod(f.fileno(), 0o644)
            os.fsync(f.fileno())
        os.replace(tempname, filename)
    except BaseException:
        os.unlink(tempname)
        raise

def package_name(atom):
    """ return the category/package part of an atom that may have a version """
    name = re.split(r'[:\[]', atom.lstrip('<>=!~*'))[0]
    return re.sub(r'-\d+(\.\d+)*[a-z]?(_(pre|p|beta|alpha|rc)\d*)*(-r\d+)?\*?$', '', name)

def change_flags(line, add, remove):
    """ return the line, an "atom flag flag ... # comment" string, with the
        flags in remove removed and those in add added, or None if no flags are
        left """
    text, sep, comment = line.partition('#')
    atom, *flags = text.split()
    add = [flag.lstrip('+') for flag in add]
    unwanted = set(remove) | set(add) | {'+' + flag for flag in add}
    flags = [flag for flag in flags if flag not in unwanted] + add
    if not flags:
        return None
    return ' '.join([atom] + flags) + ('  ' + sep + comment if sep else '')

def add_entries(lines, entries, comment):
    """ append the entries to the lines. A comment belongs to all the entries
        until the next empty line, portage shows it as the reason of a mask """
    block = []
    for line in reversed(lines):
        if line is not None:
            if not line.strip():
                break
            block.append(line)
    if block and (comment or any(line.startswith('#') for line in block)):
        lines.append('')
    if comment:
        lines.append('# ' + comment)
    lines.extend(entries)

def remove_entry(lines, number):
    """ remove a line, and the comment above it if that is only about this line """
    lines[number] = None
    start = number
    while start > 0 and (lines[start - 1] or '').startswith('#'):
        start -= 1
    before = (lines[start - 1] or '') if start else ''
    after = (lines[number + 1] or '') if number + 1 < len(lines) else ''
    if number - start == 1 and before == '' and after == '':
        lines[start] = None
        if start:
            lines[start - 1] = None

def set_user_config(filename, name='', ebuild='', comment='', add=(), remove=()):
    """
    Adds <name> or <ebuild> to <filename> with flags <add>.
    If an existing entry is found, items in <remove> are removed and <add> is added.

    If <name> and <ebuild> are not given then lines starting with something in
    remove are removed, and items in <add> are added as new lines.

    Returns True if successful.
    """
    dprint("SET_CONFIG: set_user_config(): filename = '%s'" % filename)
    if not chk_filename(filename):
        print("SET_CONFIG: '%s' is not a portage configuration file" % filename, file=sys.stderr)
        return False
    for item in (name, ebuild, *add, *remove):
        if re.search(r'[\s#"\'\\$`]', item):
            print("SET_CONFIG: illegal value '%s'" % item, file=sys.stderr)
            return False
    comment = ' '.join(comment.split())
    atom = name or ebuild
    lines = get_configlines(filename)

    def change(atom):
        """ change the lines for atom, return True if there were any """
        found = False
        for number, line in enumerate(lines):
            words = line.split()
            if not words or words[0] != atom:
                continue
            if atom in remove:
                remove_entry(lines, number)
            elif not found:
                lines[number] = change_flags(line, add, remove)
                if lines[number] is None:
                    remove_entry(lines, number)
                elif comment:
                    lines[number] = '# ' + comment + '\n' + lines[number]
            else:  # the flags were added to the first line
                lines[number] = change_flags(line, (), [*add, *remove])
            found = True
        return found

    if atom:
        found = change(atom)
        if not found and add:
            add_entries(lines, [change_flags(atom, add, ())], comment)
        elif not found and ebuild:
            # Probably tried to modify by ebuild but was listed by package.
            # Do a pass with the package name just in case
            change(package_name(ebuild))
    else:
        # list of names without flags, e.g. package.mask
        for number, line in enumerate(lines):
            words = line.split()
            if words and words[0] in remove:
                remove_entry(lines, number)
        present = {line.split()[0] for line in lines if line and line.split()}
        new = [item for item in add if item not in present]
        if new:
            add_entries(lines, new, comment)
    write_file(filename, ''.join(line + '\n' for line in lines if line is not None))
    return True

def set_make_conf(property, add=(), remove=(), replace=''):
    """
    Sets a variable in make.conf.
    If remove: removes elements of <remove> from variable string.
    If add: adds elements of <add> to variable string.
    If replace: replaces entire variable string with <replace>.

    e.g. set_make_conf('USE', add=['gtk', 'gtk2'], remove=['-gtk', '-gtk2'])
    e.g. set_make_conf('PORTAGE_NICENESS', replace='15')

    Returns True if successful, the old file is saved with a .bak extension,
    or .bak~ if make.conf is a directory.
    """
    dprint("SET_CONFIG: set_make_conf()")
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', property):
        print("SET_CONFIG: illegal property '%s'" % property, file=sys.stderr)
        return False
    for item in (*add, *remove, replace):
        # these would end the string, or be executed when a shell reads the file
        if re.search(r'["\\$`\n]', item):
            print("SET_CONFIG: illegal value '%s'" % item, file=sys.stderr)
            return False
    makefile = MakeConf(make_conf_file(property))
    if replace:
        values = replace.split()
    else:
        values = [value for value in makefile.read_property(property) if value not in remove]
        values += [value for value in add if value not in values]
    makefile.write_property(property, values)
    return True


class MakeConf:
    """Make_config
    A /etc/portage/make.conf file parsing, modifying, saving class module for porthole

    Copyright (C) 2005 - 2008 Brian Dolbec,
        Gunnar Wrobel <wrobel@gentoo.org>

    Much of the following code is derived from code used in layman
        # Author(s): Gunnar Wrobel <wrobel@gentoo.org>
    And then modified and extended for porthole's use by Brian Dolbec
    """

    def __init__(self, path):
        self.path = path
        self.data = ''
        if os.path.exists(path):
            with open(path, encoding='utf-8', errors='surrogateescape') as f:
                self.data = f.read()

    def _find(self, property):
        """ return the match object for the last definition of property, or None """
        pattern = (r'^[ \t]*(?:export[ \t]+)?%s=(?:"((?:[^"\\]|\\.)*)"|\'([^\']*)\'|([^\s"\'#]*))'
                   % re.escape(property))
        match = None
        for match in re.finditer(pattern, self.data, re.MULTILINE | re.DOTALL):
            pass
        return match

    def has_property(self, property):
        """ return True if the property is defined in the file """
        return self._find(property) is not None

    def read_property(self, property):
        """ return the value of the property as a list of words """
        match = self._find(property)
        if not match:
            return []
        value = next(group for group in match.groups() if group is not None)
        return value.replace('\\\n', ' ').split()

    def write_property(self, property, values):
        """ write the list of property values to the file and keep a copy of
            the old file """
        lines = ['']
        for value in values:
            if len(lines[-1]) > 60:
                lines.append('')
            lines[-1] += (' ' if lines[-1] else '') + value
        new = '%s="%s"' % (property, '\n     '.join(lines))
        match = self._find(property)
        if match:
            content = self.data[:match.start()] + new + self.data[match.end():]
        else:
            content = self.data
            if content and not content.endswith('\n'):
                content += '\n'
            content += new + '\n'
        if os.path.exists(self.path):
            copy = self.path + '.bak'
            if os.path.isdir(os.path.join(config_dir(), 'make.conf')):
                copy += '~'  # portage reads all the other files in it, the old values would win
            # there can be a password in it
            write_file(copy, self.data, original=self.path)
        write_file(self.path, content)
        self.data = content


def main(argv):
    """ run as a script, returns the exit status """
    global debug
    parser = argparse.ArgumentParser(prog='set_config.py', description="Change portage's user configuration")
    parser.add_argument('-v', '--version', action='version', version='set_config.py %s' % version)
    parser.add_argument('-d', '--debug', action='store_true')
    parser.add_argument('-f', dest='file', required=True, help="file to change, or make.conf")
    parser.add_argument('-n', dest='name', default='', help="package name")
    parser.add_argument('-e', dest='ebuild', default='', help="ebuild")
    parser.add_argument('-c', dest='comment', default='')
    parser.add_argument('-a', dest='add', action='append', default=[], help="flag or line to add")
    parser.add_argument('-r', dest='remove', action='append', default=[], help="flag or line to remove")
    parser.add_argument('-p', dest='property', default='', help="make.conf variable")
    parser.add_argument('-R', dest='replace', default='', help="new value of the make.conf variable")
    options = parser.parse_args(argv)
    debug = options.debug
    try:
        if options.file == 'make.conf':
            okay = set_make_conf(options.property, options.add, options.remove, options.replace)
        else:
            okay = set_user_config(options.file, options.name, options.ebuild, options.comment,
                                   options.add, options.remove)
    except OSError as e:
        print("SET_CONFIG: %s" % e, file=sys.stderr)
        okay = False
    return 0 if okay else 1

def command_options(**kwargs):
    """ return the list of command line options for main(), the keywords are
        file, name, ebuild, comment, add, remove, property and replace """
    letters = {'file': 'f', 'name': 'n', 'ebuild': 'e', 'comment': 'c', 'add': 'a',
               'remove': 'r', 'property': 'p', 'replace': 'R'}
    options = []
    for key, value in kwargs.items():
        for item in value if isinstance(value, (list, tuple)) else [value]:
            if item:
                # the values may start with a '-', so keep them in the same word
                options.append('-' + letters[key] + item)
    return options


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
