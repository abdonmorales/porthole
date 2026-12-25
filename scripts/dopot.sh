#!/bin/sh
# Helper script to update i18n/messages.pot and the translations.
# Requires sys-devel/gettext.
#
# Copyright 2005 - 2008  Tommy Iorns, Brian Dolbec
#
cd "$(dirname "$0")/.." || exit 1

find porthole -name "*.py" -o -name "*.glade" | LC_ALL=C sort |
    xgettext --files-from=- --from-code=UTF-8 --add-comments=xgettext: --add-location=file --package-name=porthole \
        -o porthole/i18n/messages.pot || exit 1

for ITEM in porthole/i18n/*.po; do
    msgmerge --quiet --update --backup=none --add-location=file "$ITEM" porthole/i18n/messages.pot
    msgfmt --check --statistics -o /dev/null "$ITEM"
done
