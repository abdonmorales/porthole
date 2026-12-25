#!/usr/bin/env python3

"""
    Portagelib Metadata Library
    Reads metadata info on packages

    Copyright (C) 2003 - 2008 Fredrik Arnerup and Daniel G. Taylor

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

import re
from xml.sax import SAXException, make_parser
from xml.sax.handler import ContentHandler, all_features

from porthole.utils import debug

# precompile regexps
re1 = re.compile(r"^\s+|\s+$")
re2 = re.compile(r"\s+")

#Define constants for the two states we care about
ALLOW_CONTENT = 1
SUPPRESS_CONTENT = 2

# fixme  use the Prefs setting if that data is available in the metadata
LANG = 'en'

def normalize_whitespace(text):
    """Remove space at beginning and end
    of string and replace all other whitespace with a single space."""
    return re1.sub("", re2.sub(" ", text))

class Metadata:
    """Represents the information in the metadata file."""
    def __init__(self):
        self.longdescription = None
        self.herds = []
        self.maintainers = []

class MetadataHandler(ContentHandler):

    def __init__(self, target):
        self.target_lang = target
        return

    def startDocument(self):
        self.path = [];  self.texts = []
        self.result = Metadata()
        #Set the initial state, and set up the stack of states
        self._state = ALLOW_CONTENT
        self._state_stack = [ALLOW_CONTENT]
        return

    def startElement(self, name, attrs):
        # Check if there is any language attribute
        lang = attrs.get('lang')
        if lang:
            # Set the state as appropriate
            if lang[:2] == self.target_lang:
                self._state = ALLOW_CONTENT
            else:
                self._state = SUPPRESS_CONTENT
        else:
            self._state = ALLOW_CONTENT
        # Always update the stack with the current state
        # Even if it has not changed
        self._state_stack.append(self._state)
        # Only add the event if the state warrants it
        if self._state == ALLOW_CONTENT:
            self.path.append(name)
            if name == "maintainer":
                self.result.maintainers.append({})
        # Todo: handle "restrict" attributes

    def characters(self, content):
        # Only save the content if the state warrants it
        if self._state == ALLOW_CONTENT and content:
            self.texts.append(content)

    def endElement(self, name):
        state = self._state_stack.pop()
        # continue with the state of the parent
        self._state = self._state_stack[-1]
        #Only complete the event if the state warrants it
        if state == ALLOW_CONTENT:
            self.path.pop()
            if name in ("pkg", "cat"):
                return  # part of the text of the parent
            text = normalize_whitespace("".join(self.texts))
            self.texts = []
            if name == "longdescription":
                self.result.longdescription = text
            elif name == "herd":
                self.result.herds.append(text)
            elif self.path and self.path[-1] == "maintainer":
                self.result.maintainers[-1][name] = text
        return

def parse_metadata(filename):
    """Read a portage metadata file and return a Metadata object,
       or None if that is not possible."""
    parser = make_parser()
    # no validation or any of that; it takes too much time
    for feature in all_features:
        parser.setFeature(feature, False)
    # need to add a prefs.lang parameter instead of hardcoding
    handler = MetadataHandler(LANG)
    parser.setContentHandler(handler)
    try:
        # parse() would use a name that is not a normal file as an URL
        with open(filename, "rb") as f:
            parser.parse(f)
    except (OSError, SAXException) as e:
        debug.dprint("METADATA: parse_metadata(); %s: %s" % (filename, e))
        return None
    return handler.result
