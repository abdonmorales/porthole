###############################################################################
# Porthole Project - A Graphical Front-end to Portage
###############################################################################
# File name: xmlmgr.py
#  Abstract: A class to encapsulate XML DOM functionality and simplify the
#            storing of Python variables in an XML format.  Created to save &
#            load user preferences and application configuration info/from
#            XML files.
#  Language: Python 2.3
#------------------------------------------------------------------------------
# Legal Information
"""
     Porthole XML Manager Module

     Copyright (C) 2004 - 2008 Wm. F. Wheeler, Brian Dolbec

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
#------------------------------------------------------------------------------
# Technical/design Notes:
#
# 1. To conserve memory, del the xmlmanager instance as soon as possible.
# 2. No error checking for opening/closing/overwriting of files is performed.
# 3. Use unique namedef's otherwise items with identical namedefs will be
#    returned as a list of values.
# 4. Namedefs can be constructed heirachically using forward slashes as
#    separators (E.G. prefs/window/x).  The leading and trailing slashes are
#    optional.
# 5. When specifying namedefs, including the root element name is optional.
# 6. __init__(None) creates an empty XML document.  You should set the .name
#    and .version properties before any items are added or the root element &
#    version will default to "xml_mgr" and "1" respectively.
# 7. The following types are supported: bool, int, long, float, complex, str,
#    unicode, list, tuple and dict.  List, tuple and dict can only contain the
#    above named types (including other lists, tuples and dictionaries).
# 8. If you try to retrieve a non-existant node the class will raise an
#    exception that can be trapped (XMLManagerError).
#
#------------------------------------------------------------------------------
# References:
#
# 1. Python XML Module Library Reference
#    http://www.python.org/doc/current/lib/
# 2. Dive Into Python - XML processing
#    http://diveintopython.org/xml_processing/index.html
#
###############################################################################

import os
import re
import sys
import tempfile
from xml.dom.minidom import getDOMImplementation, parse
from xml.parsers.expat import ExpatError


class XMLManagerError(Exception):
    """XML Manager Error exception class"""
    def __init__(self, arg = None, info = ''):
        self.arg = arg
        self.supplemental = info
    def __str__(self):
        if len(self.supplemental) > 0:
            return str(self.arg) + ": " + self.supplemental
        else:
            return str(self.arg)


class XMLManager:
    """ Simplified XML file parser/reader/writer

        Public properties:
            name - (string) name of the root element
            version - (string) value of ver attribute of root element

        Public methods:
            init__(source) - string with XML file name or None
            getitem(namedef) - returns properly typed value from document 
                stored under namedef 
            additem(namedef,value) - add the specified value under namedef.
            The type of the value is preserved in the XML document.
            save(filename) - write the XML document to the specified file
    """

    def __init__(self, source):
        """ XML class constructor.  
            Parameters: 
                source = string containing the XML file name or None to
                             create an empty DOM
            Returns: xmlmanager object instance
        """
        self.__dom = None
        if source is not None:
            try:
                self.__dom = parse(source)
                self.name = self.__dom.documentElement.tagName
                self.version = self.__dom.documentElement.getAttribute('ver')
            except (OSError, ExpatError, ValueError):  # possibly a bad/empty file
                print("XMLMGR: Error loading preferences file %s.  Setting to None to load default settings" %source, file=sys.stderr)
                self.__dom = None
                self.name = "xml_mgr"
                self.version = "1"
        else:
            self.__dom = None
            self.name = "xml_mgr"
            self.version = "1"


    def __del__(self):
        """ Default destructor """
        if self.__dom:
            self.__dom.unlink()


    def __initDOM(self):
        """ Initialize DOM if it is empty, otherwise exit """
        if self.__dom is None:
            impl = getDOMImplementation()
            self.__dom = impl.createDocument(None, self.name, None)

            # Get the root element and set the version attribute

            root = self.__dom.documentElement
            root.setAttribute('ver', self.version)


    def __FindNode(self, path_list, startnode = None):
        """ Find the specified node given in path_list
            Parameters: 
                path_list = path decomposed as a list
                startnode = starting node to search, defaults to DOM root
            Returns: the node or None if not found

             NOTE: This was written because getElementsByTagName() scans
             through all levels of the document and can give misleading
             results when duplicate element names exist across
             multiple levels. 
        """
        if startnode is None:
            if self.__dom is None:
                raise XMLManagerError("NodeNotFound", '/'.join(path_list))
            node = self.__dom.documentElement
        else:
            node = startnode

        for name in path_list:
            if not name:  # skip over empty element names
                continue
            for child in node.childNodes:
                if child.nodeType == child.ELEMENT_NODE and child.nodeName == name:
                    node = child
                    break
            else:
                raise XMLManagerError("NodeNotFound", '/'.join(path_list))
        return node

    def __NodeText(self, nodelist):
        """ Private function to extract text from child nodes """
        return "".join(node.data for node in nodelist
                       if node.nodeType == node.TEXT_NODE)

    def __InsertValue(self, pnode, nodeName, value):
        """ Private method to convert basic python variable types
             and save them as XML text
        """
        # Create the node to hold the value.
        # Non-string values must be converted to string
        # to be XML compliant.  The py_type attribute records
        # the original value's Python type

        newnode = self.__dom.createElement(nodeName)
        node = pnode.appendChild(newnode)

        # Handle None as special case

        if value is None:
            newnode.setAttribute('py_type', 'none')

        # Note: check for empty strings, they wreak havoc if you try
        # to use the .createTextNode() & appendChild() methods

        elif isinstance(value, str):
            # XML can not contain control characters, the file could not be read
            value = re.sub(r'[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '', value)
            if value:
                node.appendChild(self.__dom.createTextNode(value))

        # bool has to be tested before int, since bool is a subclass of int

        elif isinstance(value, (bool, int, float, complex)):
            newnode.setAttribute('py_type', type(value).__name__)
            node.appendChild(self.__dom.createTextNode(str(value).strip('()')))

        # Lists and tuples and dictionaries (oh my!)
        # Note: this method is called recursively to process
        # structures that contain simpler types.  Dictionaries are
        # converted to key,value tuples and typed as dict in the
        # attribute (we will sort it out later)

        elif isinstance(value, (list, tuple, dict)):
            items = value.items() if isinstance(value, dict) else value
            newnode.setAttribute('py_type', type(value).__name__)
            newnode.setAttribute('item_count', str(len(value)))
            for count, item in enumerate(items, 1):
                self.__InsertValue(node, nodeName + '-' + str(count), item)
        else:
            raise XMLManagerError("UnsupportedType", str(type(value)))


    def getitem(self, namedef=''):
        """ Get the requested node(s) from DOM tree
            Parameters: 
                namedef = string representing a node path. If not given/blank,
                            text from root of XML document will be returned.
            Returns: the data as orignally typed or None if not found
        """
        # Break path into parts and move down the path until we get to
        # the parent of the desired node (hence path[0:-2])

        path = namedef.split('/')
        node = self.__FindNode(path[0:-1])

        # Get list of nodes matching end node tag

        nodelist = node.getElementsByTagName(path[-1])
        if not nodelist:
            raise XMLManagerError("NodeNotFound", namedef)

        # Begin iterating through all the children of this node and
        # compile the node data into an list.  Type according to py_type
        # attribute, if attrib does not exist, type as 'str'

        temp_list = []  # initialize list
        attrib = None
        for node in nodelist:
            attrib = node.getAttribute('py_type')
            # strip the text values to prevent errors reloading values
            # from a saved file via the minidom built-in writexml().
            text = self.__NodeText(node.childNodes).strip()
            if attrib == 'none':
                temp_list.append(None)
            elif attrib in ('', 'str', 'unicode'):
                temp_list.append(text)
            elif attrib in ('int', 'long'):
                temp_list.append(int(text))
            elif attrib == 'float':
                temp_list.append(float(text))
            elif attrib == 'complex':
                temp_list.append(complex(text))
            elif attrib == 'bool':
                temp_list.append(text == 'True')
            elif attrib in ('list', 'tuple', 'dict'):
                count = int(node.getAttribute('item_count'))
                items = [self.getitem('%s/%s-%d' % (namedef, path[-1], y))
                         for y in range(1, count + 1)]
                if attrib == 'list':
                    temp_list.extend(items)
                else:
                    temp_list = tuple(items) if attrib == 'tuple' else dict(items)
            else:
                print("XMLMGR: %s is unknown type" % attrib, file=sys.stderr)

        # If multiple values are found, return as a list
        # otherwise, just return the single item

        if attrib not in ('list', 'tuple', 'dict') and len(temp_list) == 1:
            return temp_list[0]
        else:
            return temp_list


    def additem(self, namedef, value):
        """ Set the requested node value(s) in DOM tree
            Parameters: 
                namedef = string representing a node path.
                value = any intrinsic type Python variable, list, tuple or
                            dictionary consisting of basic Python types
            Returns: nothing
        """
        # First check to make sure DOM is initialized

        self.__initDOM()

        # Break path into parts and move down the path until we get to
        # the parent of the desired node (hence len(path)-1).  Remove
        # empty nodes (i.e. leading & trailing slashes)

        path = [name for name in namedef.split('/') if name]
        node = self.__dom.documentElement   # start with root doc element
        for name in path[:-1]:
            try:
                node = self.__FindNode([name], node)
            except XMLManagerError:
                # Node doesn't exist, create it
                node = node.appendChild(self.__dom.createElement(name))

        # Found the parent node to insert info into
        # Now create element to hold the item

        self.__InsertValue(node, path[-1], value)


    def save(self, destination):
        """ Save XML document to disk
            Parameters: 
                destination = string representing file name
            Returns: nothing (except satisfaction ;) )
        """
        # write to a temporary file first, so that an error (disk full, etc.)
        # can not leave the user with a truncated file.
        self.__initDOM()
        destination = os.path.realpath(destination)
        fd, tmpname = tempfile.mkstemp(dir=os.path.dirname(destination))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                self.__dom.writexml(file, addindent='\t', newl='\n', encoding='utf-8')
            os.replace(tmpname, destination)
        except BaseException:
            os.unlink(tmpname)
            raise
