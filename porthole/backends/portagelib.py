#!/usr/bin/env python3

"""
    PortageLib
    An interface library to Gentoo's Portage

    Copyright (C) 2003 - 2009 Fredrik Arnerup, Daniel G. Taylor,
    Wm. F. Wheeler, Brian Dolbec, Tommy Iorns

    Copyright(c) 2004, Karl Trygve Kalleberg <karltk@gentoo.org>
    Copyright(c) 2004, Gentoo Foundation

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
import sys
import traceback
from gettext import gettext as _

from porthole.backends import set_config
from porthole.backends.metadata import parse_metadata
from porthole.backends.properties import Properties
from porthole.sterminal import SimpleTerminal
from porthole.utils import debug, utils
from porthole.utils.dispatcher import Dispatcher

try:
    import portage
    import portage.const as portage_const
    from portage.dep import Atom, match_from_list, use_reduce
    from portage.exception import (
        FileNotFound,
        InvalidAtom,
        InvalidDependString,
        OperationNotPermitted,
        PermissionDenied,
        PortageException,
    )

    from porthole.backends.portdb import LimitedPortdb, RepositoryError, check_repositories, usable_file
except ImportError as e:
    sys.exit(_('Could not find portage module.\n'
         'Are you sure this is a Gentoo system?') + '\n%s' % e)

debug.dprint("PORTAGELIB: portage version = " + portage.VERSION)


# the variables with the dependencies of a package
DEPEND_KEYS = ("RDEPEND", "PDEPEND", "IDEPEND", "DEPEND", "BDEPEND")

# the part of an ebuild variable that is used, an ebuild in the Gentoo repository
# has at most a few hundred words in the ones that porthole shows
MAX_WORDS = 2000
MAX_LENGTH = 65536  # characters
# the longest reason in the Gentoo repository has 30 lines with 1094 characters
MAX_REASON_LINES = 30
MAX_REASON_LENGTH = 1500


def run_set_config(callback=None, **options):
    """ run set_config.py as root with the options from
        set_config.command_options(), callback is called when it finished """
    # -I: don't let the user's environment influence what runs as root
    command = utils.su_command([sys.executable, '-I', set_config.__file__]
                               + set_config.command_options(**options))
    debug.dprint("PORTAGELIB: run_set_config(); command = %s" % command)
    app = SimpleTerminal(command, False, dprint_output='SET_CONFIG CHILD APP: ',
                         callback=callback and Dispatcher(callback))
    app._run()

def set_make_conf(property, add='', remove='', replace='', callback=None):
    """
    Sets a variable in make.conf.
    If remove: removes elements of <remove> from variable string.
    If add: adds elements of <add> to variable string.
    If replace: replaces entire variable string with <replace>.

    e.g. set_make_conf('USE', add=['gtk', 'gtk2'], remove=['-gtk', '-gtk2'])
    e.g. set_make_conf('PORTAGE_NICENESS', replace='15')
    """
    debug.dprint("PORTAGELIB: set_make_conf()")
    if isinstance(add, str):
        add = add.split()
    if isinstance(remove, str):
        remove = remove.split()
    if isinstance(replace, list):
        replace = ' '.join(replace)

    def finished(*args):
        reload_portage()
        if callback:
            callback()

    if utils.is_root() or os.access(os.path.dirname(set_config.make_conf_file(property)), os.W_OK):
        okay = set_config.set_make_conf(property, add, remove, replace)
        finished()
        return okay
    run_set_config(finished, file='make.conf', property=property, add=add, remove=remove, replace=replace)
    return True

def reload_portage():
    """reload portage's configuration, needed to notice changes in its files"""
    debug.dprint('PORTAGELIB: reloading portage')
    try:
        settings.reset()
    except RepositoryError as e:  # go on with the old settings
        print("!!! porthole: %s" % e, file=sys.stderr)

def split_atom_pkg( pkg ):
    """Extract [category/package, atoms, version] from some ebuild identifier"""
    pkg = str(pkg)
    try:
        atom = Atom(pkg, allow_wildcard=True, allow_repo=True)
    except InvalidAtom:
        # most likely an ebuild name (category/package-version) without operator
        parts = portage.catpkgsplit(pkg.lstrip('!'))
        if not parts:
            debug.dprint("PORTAGELIB split_atom_pkg(): issues with '%s'" % pkg)
            return ['', '', '']
        version = parts[2] if parts[3] == 'r0' else '-'.join(parts[2:])
        return ['/'.join(parts[:2]), '', version]
    prefix = ''
    if atom.blocker:
        prefix = '!!' if atom.blocker.overlap.forbid else '!'
    operator, version = atom.operator or '', atom.version or ''
    if operator == '=*':
        operator = '='
        version += '*'
    if version.endswith('-r0'):
        version = version[:-3]
    return [str(atom.cp), prefix + operator, version]

def get_use_flag_dict(portdir):
    """ Get all the use flags and return them as a dictionary
        key = use flag forced to lowercase, 'category/package:flag' for the
               description that is specific to a package
        data = list[0] = 'local' or 'global'
               list[1] = 'package-name'
               list[2] = description of flag
    """
    flags = {}
    # process standard use flags
    for item in portage.grabfile(portdir + '/profiles/use.desc'):
        flag, sep, description = item.partition(' - ')
        flags[flag.strip().lower()] = ['global', '', description]
    # process local (package specific) use flags
    for item in portage.grabfile(portdir + '/profiles/use.local.desc'):
        name, sep, description = item.partition(' - ')
        package, sep, flag = name.strip().lower().partition(':')
        if not sep:
            debug.dprint("PORTAGELIB: get_use_flag_dict(); can't handle: %s" % item)
            continue
        data = ['local', package, description]
        flags[package + ':' + flag] = data
        flags.setdefault(flag, data)
    return flags

def get_use_flag_description(flag, full_name):
    """ return the description of the use flag for the package, or None if
        it is not known """
    flag = flag.lstrip('+-').lower()
    for key in (full_name.lower() + ':' + flag, flag):
        if key in settings.UseFlagDict:
            return settings.UseFlagDict[key][2]
    return None

def get_arch():
    """Return host CPU architecture"""
    return settings.settings["ARCH"]

def get_cpv_use(cpv):
    """uses portage to determine final USE flags and settings for an emerge"""
    debug.dprint("PORTAGELIB: get_cpv_use(); cpv = " + cpv)
    # use a copy, other threads could be using the settings
    mysettings = portage.config(clone=settings.settings)
    mydb = settings.portdb if settings.portdb.cpv_exists(cpv) else settings.vartree.dbapi
    mysettings.setcpv(cpv, mydb=mydb)
    return (mysettings['PORTAGE_USE'].split(), mysettings.get("USE_EXPAND_HIDDEN", "").split(),
            list(mysettings.usemask), list(mysettings.useforce))

def get_name(full_name):
    """Extract name from full name."""
    return full_name.split('/')[1]

def get_category(full_name):
    """Extract category from full name."""
    return full_name.split('/')[0]

def get_full_name(ebuild):
    """Extract category/package from some ebuild identifier"""
    return split_atom_pkg(ebuild)[0]

def get_installed(package_name):
    """Extract installed versions from package_name.
    package_name can be the short package name ('eric'), long package name ('dev-util/eric')
    or a version-matching string ('>=dev-util/eric-2.5.1:2[flag1 flag2]')
    """
    return settings.vartree.dep_match(str(package_name)) or []

def get_installed_dep(dep, use):
    """Extract installed versions that satisfy a dependency of a package
    that has the use flags in the list enabled"""
    try:
        atom = Atom(dep)
        if atom.use and atom.use.conditional:  # e.g. cat/package[flag?]
            atom = atom.evaluate_conditionals(use)
        return settings.vartree.dep_match(atom) or []
    except PortageException as e:
        debug.dprint("PORTAGELIB: get_installed_dep(); '%s': %s: %s" % (dep, type(e).__name__, e))
        return []

def get_dependents(full_name):
    """Returns the installed packages that depend on an installed package, a
    sorted list of (ebuild, dependency, [names of the dependency variables])"""
    installed = set(get_installed(full_name))
    if not installed:
        return []
    vardb = settings.vartree.dbapi
    found = {}
    for cpv in vardb.cpv_all():
        if cpv in installed:
            continue
        try:
            eapi, use, *depends = vardb.aux_get(cpv, ["EAPI", "USE", *DEPEND_KEYS])
            use = use.split()
            for key, depend in zip(DEPEND_KEYS, depends, strict=True):
                if full_name not in depend:  # parsing it takes much longer
                    continue
                for dep in use_reduce(depend, uselist=use, eapi=eapi, flat=True):
                    # not || or a blocker, and skip e.g. cat/package-data
                    if (not dep.startswith(("|", "!")) and get_full_name(dep) == full_name
                            and installed.intersection(get_installed_dep(dep, use))):
                        found.setdefault((str(cpv), dep), []).append(key)
        except (OSError, KeyError, PortageException) as e:  # it could be unmerged now
            debug.dprint("PORTAGELIB: get_dependents(); '%s': %s: %s" % (cpv, type(e).__name__, e))
    return sorted((cpv, dep, keys) for (cpv, dep), keys in found.items())

def xmatch(*args, **kwargs):
    """Pass arguments on to portage's caching match function.
    xmatch('match-all',package-name) returns all ebuilds of <package-name> in a list,
    xmatch('match-visible',package-name) returns non-masked ebuilds,
    xmatch('match-list',package-name,mylist=list) checks for <package-name> in <list>
    There are more possible arguments.
    package-name may be, for example:
       gnome-base/control-center            ebuilds for gnome-base/control-center
       control-center                       ebuilds for gnome-base/control-center
       >=gnome-base/control-center-2.8.2    only ebuilds with version >= 2.8.2
    """
    if args[0] == 'match-list':  # portage's xmatch() does not have this anymore
        try:
            return match_from_list(args[1], list(kwargs['mylist']))
        except PortageException as e:
            debug.dprint("PORTAGELIB: xmatch(); no match for '%s': %s" % (args[1], e))
            return []
    try:
        result = settings.portdb.xmatch(*args, **kwargs)
    except (OSError, FileNotFound, OperationNotPermitted, PermissionDenied) as e:
        # e.g. an overlay with an ebuild that is a directory. The error would
        # stop the search for upgrades, and then the other ones are not found
        debug.dprint("PORTAGELIB: xmatch(); '%s': %s" % (args[1], e))
        return '' if args[0].startswith("bestmatch") else []
    # return a copy if it is a list, portage caches the original
    return result if isinstance(result, str) else list(result or [])

def get_version(ebuild):
    """Extract version number from ebuild name"""
    parts = portage.catpkgsplit(ebuild) if ebuild else None
    if not parts:
        return ''
    if parts[3] != 'r0':
        return parts[2] + '-' + parts[3]
    return parts[2]

def get_versions(full_name, include_masked = True):
    """Returns all available ebuilds for the package"""
    # Note: this is slow, especially when include_masked is false
    criterion = 'match-all' if include_masked else 'match-visible'
    return xmatch(criterion, str(full_name))

def get_hard_masked(full_name):
    """Returns two lists of the ebuilds that are masked by package.mask, the
       second one is without those that are unmasked by package.unmask"""
    full_name = str(full_name)
    masked = []
    # the atoms are not strings in newer versions of portage
    for atom in map(str, settings.settings.pmaskdict.get(full_name) or ()):
        # an entry like -cat/package removes a mask from a parent profile
        if not atom.startswith('-'):
            masked += [cpv for cpv in xmatch("match-all", atom) if cpv not in masked]
    unmasked = set()
    for atom in map(str, settings.settings.punmaskdict.get(full_name) or ()):
        if not atom.startswith('-'):
            unmasked.update(xmatch("match-all", atom))
    return masked, [cpv for cpv in masked if cpv not in unmasked]

def get_installed_files(ebuild):
    """Get a list of installed files for an ebuild, assuming it has
    been installed."""
    path = os.path.join(settings.settings['EROOT'], portage_const.VDB_PATH, ebuild, "CONTENTS")
    files = []
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                kind, sep, name = line.rstrip('\n').partition(' ')
                if kind == 'obj':  # obj <path> <md5> <mtime>
                    name = name.rsplit(' ', 2)[0]
                elif kind == 'sym':  # sym <path> -> <target> <mtime>
                    name = name.split(' -> ')[0]
                if name:
                    files.append(name)
    except OSError as e:
        debug.dprint("PORTAGELIB: get_installed_files(); %s" % e)
    files.sort()
    return files

def best(versions):
    """returns the best version in the list"""
    return portage.best(versions)

def get_best_ebuild(full_name):
    return xmatch("bestmatch-visible", str(full_name))

def get_dep_ebuild(dep):
    """progreesively checks for available ebuilds that match the dependency.
    returns what it finds as up to three options."""
    best_ebuild = keyworded_ebuild = masked_ebuild = ''
    dep = str(dep).lstrip('!')
    try:
        best_ebuild = xmatch("bestmatch-visible", dep)
        if not best_ebuild:
            hardmasked = get_hard_masked(get_full_name(dep))[1]
            matches = xmatch("match-all", dep)
            masked_ebuild = best(matches)
            keyworded_ebuild = best([m for m in matches if m not in hardmasked])
    except PortageException as e:
        debug.dprint("PORTAGELIB: get_dep_ebuild(); '%s': %s" % (dep, e))
    return best_ebuild, keyworded_ebuild, masked_ebuild

def get_archlist():
    """lists the architectures accepted by portage as valid keywords"""
    return settings.settings["PORTAGE_ARCHLIST"].split()

def get_masking_reason(ebuild):
    """Strips trailing \\n from, and returns the masking reason given by portage"""
    try:
        reason, location = portage.getmaskingreason(ebuild, settings=settings.settings,
                                                    portdb=settings.portdb, return_location=True)
    except (AttributeError, KeyError, PortageException) as e:  # the ebuild has an error
        debug.dprint("PORTAGELIB: get_masking_reason(); '%s': %s" % (ebuild, e))
        reason = None
    if not reason:
        return _('No masking reason given')
    # it is shown in a dialog, the user has to see what is below it
    shown = "\n".join(reason.split("\n")[:MAX_REASON_LINES])[:MAX_REASON_LENGTH]
    if len(shown) < len(reason.rstrip("\n")):
        reason = shown + "...\n"
    if location is not None:
        reason += "in file: " + location
    return reason.rstrip("\n")

def get_masking_status(ebuild):
    """Returns the reasons why the ebuild is masked, an empty list if it is not.
    'keyword' if it only is in testing, 'no keyword' if it has none for this
    architecture, 'mask' for package.mask, or else a text from portage"""
    names = {'~%s keyword' % get_arch(): 'keyword', 'missing keyword': 'no keyword', 'package.mask': 'mask'}
    # use a copy, the original is locked
    mysettings = portage.config(clone=settings.settings)
    try:
        return [names.get(reason, reason)
                for reason in portage.getmaskingstatus(ebuild, settings=mysettings, portdb=settings.portdb)]
    except (KeyError, PortageException) as e:  # there is no such ebuild
        debug.dprint("PORTAGELIB: get_masking_status(); '%s': %s" % (ebuild, e))
        return []

def get_size(mycpv):
    """ Returns size of package to fetch. """
    ebuild, tree = settings.portdb.findname2(mycpv)
    if not ebuild:
        return ''
    manifest = os.path.join(os.path.dirname(ebuild), "Manifest")
    if os.path.lexists(manifest) and not usable_file(manifest):
        debug.dprint("PORTAGELIB: get_size; can not use '%s'" % manifest)
        return "Unknown (missing digest)"
    try:
        files = settings.portdb.getFetchMap(mycpv, mytree=tree)
        repo = settings.portdb.repositories.get_repo_for_location(tree)
        manifest = repo.load_manifest(os.path.dirname(ebuild), settings.settings["DISTDIR"])
        size = manifest.getDistfilesSize(files)
    except (KeyError, InvalidDependString) as e:
        debug.dprint("PORTAGELIB: get_size; ebuild: %s, exception: %s" % (mycpv, e))
        return "Unknown (missing digest)"
    return f"{size // 1024:,} kB"

def limit_value(value):
    """Returns the value of an ebuild variable, without the end if it has so many
       words that it would take minutes to show them"""
    if len(value) <= MAX_WORDS:
        return value
    return ' '.join(value[:MAX_LENGTH].split()[:MAX_WORDS])

def get_properties(ebuild):
    """Get all ebuild variables in one chunk."""
    ebuild = str(ebuild or '')
    if not ebuild:
        return Properties()
    # if it is not in the portage tree then use the installed one
    for dbapi in (settings.portdb, settings.vartree.dbapi):
        try:
            if dbapi.cpv_exists(ebuild):
                values = map(limit_value, dbapi.aux_get(ebuild, portage.auxdbkeys))
                return Properties(dict(zip(settings.keys, values, strict=True)))
        except (OSError, KeyError, PortageException) as e: # Sync being performed may delete files
            debug.dprint(" * PORTAGELIB: get_properties(): %s: %s" % (ebuild, e))
    return Properties()

def get_overlay(cpv):
    """Returns the directory of the repository that has the ebuild, or an
       empty string if there is none that has it (anymore)."""
    return get_path_and_overlay(cpv)[1]

def get_path_and_overlay(cpv):
    """Returns the paths of the ebuild and of its repository"""
    if '/' not in cpv:
        return '', ''
    path, tree = settings.portdb.findname2(cpv)
    return path or '', tree or ''

def get_overlay_name(ovl):
    return settings.repos.get(ovl, "????")

def get_path(cpv):
    """Returns a path to the specified category/package-version"""
    return get_path_and_overlay(cpv)[0]

def get_package_file(full_name, name):
    """Returns the path of a file, e.g. metadata.xml, in the directory of the
       package, or an empty string if there is no such file. If there are more
       then it is the one from the repository with the highest priority"""
    for tree in reversed(settings.portdb.porttrees):
        path = os.path.join(tree, full_name, name)
        if usable_file(path):
            return path
    return ''

def get_metadata(package):
    """Get the metadata for a package"""
    filename = get_package_file(package, "metadata.xml")
    return parse_metadata(filename) if filename else None

def get_system_pkgs(): # lifted from gentoolkit
    """Returns a list, first the resolved system packages,
    then the unresolved packages."""
    resolved = []
    unresolved = []
    for x in settings.settings.packages:
        cpv = x.strip()
        if cpv.startswith("*"):
            atom = cpv[1:]
            pkg = settings.vartree.dep_bestmatch(atom)
            if pkg:
                resolved.append(get_full_name(pkg))
            else:
                unresolved.append(get_full_name(atom))
    return resolved + unresolved

def get_allnodes():
    """Returns the names of all available packages"""
    return settings.portdb.cp_all()

def get_installed_list():
    """Returns the names of all installed packages"""
    return settings.vartree.dbapi.cp_all()


def load_trees():
    """Returns portage's databases. emerge has a function for it too, but that also loads
       the package sets of all repositories. Porthole does not use them, and a set can
       consist of a file without an end or of all files of the computer.
       Raises RepositoryError if portage can't read them"""
    options = {option: os.environ.get(name) for option, name in (
        ("config_root", "PORTAGE_CONFIGROOT"), ("target_root", "ROOT"), ("sysroot", "SYSROOT"), ("eprefix", "EPREFIX"))}
    try:
        trees = portage.create_trees(**options)
        for root_trees in trees.values():
            root_trees["vartree"].settings._init_dirs()
    except Exception as e:  # there is something in a repository that portage does not expect
        traceback.print_exc()
        raise RepositoryError(_("Portage can't read its configuration or one of the repositories, "
                                "emerge will not work either:\n%s") % utils.shorten(str(e), 500)) from e
    return trees[trees._target_eroot]


class PortageSettings:
    """portage's settings and databases"""
    def __init__(self):
        # lower case is nicer
        self.keys = [key.lower() for key in portage.auxdbkeys]
        self.portdb = None
        self.ready_callback = None
        self.reset()

    def set_ready_callback(self, callback):
        """The callback gets the names of packages when there is more known about them
           than before. It took too long to wait for that when they were displayed"""
        self.ready_callback = callback

    def report_ready(self, names):
        if self.ready_callback:
            self.ready_callback(names)

    def reset(self):
        """reset remaining run once variables after a sync or other mods"""
        debug.dprint("PORTAGELIB: Settings.reset();")
        check_repositories()
        trees = load_trees()
        self.settings = trees["vartree"].settings
        if self.portdb:
            self.portdb.close()
        LimitedPortdb.limit(trees["porttree"].dbapi, self.report_ready)
        self.portdb = trees["porttree"].dbapi
        self.vartree = trees["vartree"]
        # the main repository
        self.portdir = self.portdb.repositories.mainRepoLocation() or self.settings['PORTDIR']
        self.config_root = self.settings['PORTAGE_CONFIGROOT']
        self.user_config_dir = portage_const.USER_CONFIG_PATH
        self.reload_world()
        self.SystemUseFlags = self.settings["USE"].split()
        self.UseFlagDict = get_use_flag_dict(self.portdir)
        # repository names by their location
        self.repos = {location: name for name, location in self.portdb.treemap.items()}

    def reload_world(self):
        """read the names of the packages in the world file"""
        debug.dprint("PORTAGELIB: reload_world();")
        filename = os.path.join(self.settings['EROOT'], portage_const.WORLD_FILE)
        world = portage.grabfile(filename)
        if not world and not os.access(filename, os.R_OK):
            debug.dprint("PORTAGELIB: reload_world(); Failed to read the world file: '%s'" % filename)
        # the entries can have a slot and other restrictions
        self._world = {get_full_name(atom) for atom in world}

    def get_world(self):
        return self._world

try:
    settings = PortageSettings()
except RepositoryError as e:
    sys.exit(str(e))
