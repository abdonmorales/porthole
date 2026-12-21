"""Compiles the translations, everything else is in pyproject.toml."""

import shutil
import subprocess
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildPy(build_py):
    """Also compile i18n/<language>.po to i18n/<language>/LC_MESSAGES/porthole.mo"""

    def run(self):
        super().run()
        if self.editable_mode:
            return
        if not shutil.which("msgfmt"):
            self.warn("msgfmt (gettext) was not found, porthole will only be available in English")
            return
        for source in sorted(Path("porthole/i18n").glob("*.po")):
            # e.g. "de" for de_DE.po, so that it is also used for de_AT
            language = source.stem.split("_")[0]
            target = Path(self.build_lib, source.parent, language, "LC_MESSAGES", "porthole.mo")
            target.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["msgfmt", "--check-format", "-o", str(target), str(source)], check=True)


setup(cmdclass={"build_py": BuildPy})
