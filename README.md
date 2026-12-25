# Porthole 1.0.1

[![CI](https://github.com/abdonmorales/porthole/actions/workflows/ci.yml/badge.svg)](https://github.com/abdonmorales/porthole/actions/workflows/ci.yml)

Porthole is a GTK-based frontend for Portage (the Gentoo package management system). It features a hierarchical view of packages and supports fast searches and dependency calculations. Porthole also supports basic emerge features (emerge, unmerge, sync, upgrade world).

Porthole is released under the GPL v2, see [COPYING](COPYING).

Porthole is partially based on an earlier program called gportage, which has been discontinued in favour of Porthole.

## What's New in 1.0.1

This version fixes security problems. Most important, the output of a package that is being built could get your doas password on systems that hide the processes of other users (`hidepid`), and packages from an untrusted overlay could freeze Porthole or fill the memory.

## What's New in 1.0.0

- **Several packages at once** -- Select packages with Ctrl or Shift and emerge or unmerge them with one command
- **Masked packages** -- Porthole offers to accept the keyword or to unmask a package when you emerge it
- **Comments** -- Say why when you change a package's keywords, use flags or masks, it is written above the entry
- **Use flags** -- A new tab to change the use flags of a package
- **Search filters** -- Find packages by use flag, architecture or status, e.g. `editor use:gtk is:installed`
- **Testing versions** -- They have a `~` in the package list
- **Your own commands** -- Use another package manager or a wrapper instead of emerge
- **Translations** -- German, French, Italian, Polish, Russian and Vietnamese are complete again

For a full history of changes, see [NEWS](NEWS).

## Requirements

- Python >= 3.10
- PyGObject (GTK 3 bindings)
- GTK 3
- Portage (Gentoo package manager)
- gettext (only to build it, for the translations)
- Optional: sudo, doas or pkexec to emerge packages as a normal user

### System Dependencies (Gentoo)

```bash
emerge --ask dev-python/pygobject x11-libs/gtk+:3
```

## Installation

### From Gentoo Ebuild (Recommended)

The recommended way to install Porthole on Gentoo is via the ebuild, in a local overlay. Run these commands as root.

If you do not have a local overlay yet, create one:

```bash
mkdir -p /var/db/repos/local/{metadata,profiles} /etc/portage/repos.conf
echo "masters = gentoo" > /var/db/repos/local/metadata/layout.conf
echo "local" > /var/db/repos/local/profiles/repo_name
printf '[local]\nlocation = /var/db/repos/local\n' > /etc/portage/repos.conf/local.conf
```

Download `porthole-1.0.1.ebuild` from the [Releases](https://github.com/abdonmorales/porthole/releases) page and add it to the overlay:

```bash
mkdir -p /var/db/repos/local/app-portage/porthole
cp porthole-1.0.1.ebuild /var/db/repos/local/app-portage/porthole/
ebuild /var/db/repos/local/app-portage/porthole/porthole-1.0.1.ebuild manifest
```

The ebuild has the testing keyword (`~amd64`, `~x86`). On a stable system, accept it for Porthole:

```bash
mkdir -p /etc/portage/package.accept_keywords
echo "app-portage/porthole" >> /etc/portage/package.accept_keywords/porthole
```

If `/etc/portage/package.accept_keywords` is a file on your system, add the line to that file instead.

Then install it:

```bash
emerge --ask app-portage/porthole
```

### From Source

Gentoo does not let pip change the system's Python packages, so install Porthole in a virtual environment there. `--system-site-packages` gives it access to Portage and PyGObject.

```bash
git clone https://github.com/abdonmorales/porthole.git
cd porthole
python -m venv --system-site-packages ~/porthole-venv
~/porthole-venv/bin/pip install .
~/porthole-venv/bin/porthole
```

### From Tarball

Same as above, with the source tarball from the [Releases](https://github.com/abdonmorales/porthole/releases) page:

```bash
tar xzf porthole-1.0.1.tar.gz
cd porthole-1.0.1
python -m venv --system-site-packages ~/porthole-venv
~/porthole-venv/bin/pip install .
~/porthole-venv/bin/porthole
```

## Development

### Setting Up

```bash
git clone https://github.com/abdonmorales/porthole.git
cd porthole
pip install -e ".[dev]"
```

### Running Tests

```bash
pytest tests/ -v
```

The tests that need GTK, Portage or a display are skipped where these are missing. Run them on a Gentoo system to test everything, for example with [Xvfb](https://www.x.org/releases/current/doc/man/man1/Xvfb.1.xhtml).

### Linting

```bash
pip install ruff
ruff check porthole/ tests/
```

### Building

```bash
pip install build
python -m build
```

## Running Locally

To run Porthole from the source tree without installing:

```bash
python scripts/porthole --local
```

Add `--debug ALL` to print debug messages.

## Bug Reports

We welcome bug reports! Please use the issue tracker at:
https://github.com/abdonmorales/porthole/issues

Please include the version of Porthole you experienced the bug in.

## Contact

- Repository: https://github.com/abdonmorales/porthole
- Brian Dolbec (original lead): dol-sen@users.sourceforge.net

### Original Authors (inactive/retired)

- Fredrik Arnerup (inactive)
- Daniel G. Taylor (retired)
- William F. Wheeler (retired)

### Contributors

- Abdon Morales ([@abdonmorales](https://github.com/abdonmorales))

See [AUTHORS](AUTHORS) for the full list.

## License

Porthole is free software; you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation; either version 2 of the License, or (at your option) any later version. See [COPYING](COPYING) for details.
