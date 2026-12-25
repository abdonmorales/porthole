#!/usr/bin/env python3

'''
    Porthole Utils Package
    Holds common functions for Porthole

    Copyright (C) 2003 - 2008 Fredrik Arnerup, Daniel G. Taylor
    Brian Dolbec, Wm. F. Wheeler, Tommy Iorns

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

import re

from porthole._xml.xmlmgr import XMLManager

# The number of characters of a line that are compared. For some of the regular
# expressions a line that is 10 times as long needs 1000 times as much time.
MAX_LENGTH = 2000


class PortholeConfiguration:
    """ Holds all of Porthole's developer configurable settings """
    def __init__(self):
        self.DATA_PATH = ''

    def set_path(self, DATA_PATH):
        self.DATA_PATH = DATA_PATH

    def load(self):
        dom = XMLManager(self.DATA_PATH + 'config/configuration.xml')

        # Handle all the regular expressions.  They will be compiled
        # within this object for the sake of efficiency.

        filterlist = ['info', 'warning', 'error', 'caution', 'needaction', 'badpassword']
        for filter in filterlist:
            patternlist = dom.getitem(''.join(['/re_filters/',filter])) # e.g. '/re_filters/info'
            attrname = ''.join([filter, '_re_list'])
            setattr(self, attrname, []) # e.g. self.info_re_list = []
            for regexp in patternlist:
                getattr(self, attrname).append(re.compile(regexp))
            patternlist = dom.getitem(''.join(['/re_filters/not',filter])) # e.g. '/re_filters/notinfo'
            attrname = ''.join([filter, '_re_notlist'])
            setattr(self, attrname, []) # e.g. self.info_re_notlist = []
            for regexp in patternlist:
                getattr(self, attrname).append(re.compile(regexp))

        self.emerge_re = re.compile(dom.getitem('/re_filters/emerge'))
        self.ebuild_re = re.compile(dom.getitem('/re_filters/ebuild'))
        self.merged_re = re.compile(dom.getitem('/re_filters/merged'))
        del dom

    def _match(self, name, teststring):
        ''' return true if teststring matches one of the regular expressions
            in the list with that name, and none in its notlist '''
        teststring = teststring[:MAX_LENGTH]
        return (any(regexp.match(teststring) for regexp in getattr(self, name + '_re_list'))
                and not any(regexp.match(teststring) for regexp in getattr(self, name + '_re_notlist')))

    def isInfo(self, teststring):
        ''' Parse string, return true if it matches info
            reg exp and its not in the reg exp notlist'''
        return self._match('info', teststring)

    def isWarning(self, teststring):
        ''' Parse string, return true if it matches warning reg exp '''
        return self._match('warning', teststring)

    def isCaution(self, teststring):
        ''' Parse string, return true if matches caution regexp '''
        return self._match('caution', teststring)

    def isError(self, teststring):
        ''' Parse string, return true if belongs in error tab '''
        return self._match('error', teststring)

    def isEmerge(self, teststring):
        ''' Parse string, return true if it is the initial emerge line '''
        return self.emerge_re.match(teststring) is not None

    def isMerged(self, teststring):
        ''' Parse string, return true if it is the merged line '''
        return self.merged_re.search(teststring) is not None

    def isAction(self, teststring):
        '''
        Returns True if teststring matches the pre-set criteria for notification of an
        action the user is recommended to take, such as etc-update or revdep-rebuild.
        '''
        return self._match('needaction', teststring)

    def isBadPassword(self, teststring):
        ''' Parse string, return true if the password was not accepted '''
        return self._match('badpassword', teststring)
