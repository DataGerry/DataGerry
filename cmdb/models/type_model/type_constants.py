# DataGerry - OpenSource Enterprise CMDB
# Copyright (C) 2026 becon GmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Shared constants for CmdbTypes

Names the ACL rights guarding the CmdbType REST routes so the routes and any other consumer
stay aligned on the literal strings instead of repeating them. Mirrors the SectionTemplateRight
convention in ``section_template_constants``.

Also holds DG_LOCATION_FIELD_NAME, the reserved name of the one location field a CmdbType may
declare - the renderer, the CI Explorer, DocAPI and both importers all identify it by that name,
DEFAULT_PORT_SECTION_INDEX / MIN_PORT_SECTION_INDEX, the position the ports section falls back to and
the lowest one it may be given, and NestedSummaryKey, the keyset of a nested-summary entry.

FIELD_VALUE_MAX_LENGTHS caps how many characters an object may store in a free-text field, per field
kind: the one size rule every CmdbType's text and textarea fields follow, whatever the type

IDENTIFIER_FORBIDDEN_CHARACTERS, IdentifierKind and TypeIdentifierError are the vocabulary of the identifier rule
(``type_identifier_rules``): what a NEW field or section name may not be
"""
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

# The key the old type ACL block was stored and sent under - no part of a CmdbType: a type write sending it is refused,
# an import or a transfer file carrying it has it dropped
LEGACY_ACL_KEY: str = 'acl'

# Reserved name of the location field. A CmdbType has at most one field of type FieldType.LOCATION
# and it always carries this name; every consumer that resolves a location value looks it up by it
DG_LOCATION_FIELD_NAME: str = 'dg_location'

# Where the ports section sits when a CmdbType says nothing about it: first, above every declared
# section. Also the value forced onto a type that does not use ports, so the key is never a stale
# position left over from a type that once did
DEFAULT_PORT_SECTION_INDEX: int = 0

# The lowest position the ports section may be given. Same number as the default, but a different
# statement: 0 is where an unspecified index lands, and it is also the first slot that exists
MIN_PORT_SECTION_INDEX: int = 0

# The most characters a single-line text value may hold - a name, a number, a short label
TEXT_VALUE_MAX_LENGTH: int = 255

# The most characters a textarea value may hold - notes and descriptions, kept well below the size at
# which one value would crowd a MongoDB document and the change-log entry that copies it
TEXTAREA_VALUE_MAX_LENGTH: int = 65536

# The most characters a link value may hold - the length every common browser and server reads a URL up to
LINK_VALUE_MAX_LENGTH: int = 2048

# An icon value: the longest side of the stored PNG, in pixels - an upload is scaled down to it
ICON_MAX_SIDE: int = 128

# An icon value: the most bytes the stored PNG may hold - a converted icon over it is reduced to 256 colours, then
# refused. Every object read and change-log entry carries it, so it stays small
ICON_MAX_BYTES: int = 32 * 1024

# An icon upload: the most bytes the sent image may hold before it is converted
ICON_MAX_UPLOAD_BYTES: int = 2 * 1024 * 1024

# An icon upload: the most pixels the sent image may declare - checked from its header, before it is decoded, so a
# small file unpacking into a huge image never reaches memory
ICON_MAX_SOURCE_PIXELS: int = 4096 * 4096

# The length cap of each free-text field kind (a link is typed too). A kind missing here has no length cap
FIELD_VALUE_MAX_LENGTHS: dict[FieldType, int] = {
    FieldType.TEXT: TEXT_VALUE_MAX_LENGTH,
    FieldType.TEXTAREA: TEXTAREA_VALUE_MAX_LENGTH,
    FieldType.LINK: LINK_VALUE_MAX_LENGTH,
}


class TypeRight(BaseStrEnum):
    """
    ACL right identifiers guarding the CmdbType REST routes
    """
    ADD = 'base.framework.type.add'
    VIEW = 'base.framework.type.view'
    EDIT = 'base.framework.type.edit'
    DELETE = 'base.framework.type.delete'


class NestedSummaryKey(BaseStrEnum):
    """
    Keys of one entry in a reference field's ``summaries`` list

    A `FieldType.REFERENCE` field may override, per referenced CmdbType, which summary fields and
    which summary line the renderer shows for it. Each override is one entry in the field
    definition's ``summaries`` list, addressed by the referenced type's public_id

    Attributes:
        TYPE_ID: public_id of the referenced CmdbType this entry applies to
        FIELDS: Names of the fields to summarise for that type
        LINE: Summary-line template to render for that type
        PREFIX: Whether the referenced type's label prefixes the rendered summary line
    """
    TYPE_ID = 'type_id'
    FIELDS = 'fields'
    LINE = 'line'
    PREFIX = 'prefix'


# What an entry of a reference field's ``summaries`` list means when it leaves `prefix` out. The type write
# schema fills the same value in, so an entry read without the key renders as if it had been written
# through the type route
NESTED_SUMMARY_PREFIX_DEFAULT: bool = True


# The characters a new field or section identifier may not contain: the object import template writes a field's
# identifier as `[<name>]` at the end of its column header and reads it back with a bracket-free pattern
# (importer_constants.CSV_HEADER_IDENTIFIER_PATTERN), so a bracket inside the name cannot be read back
IDENTIFIER_FORBIDDEN_CHARACTERS: tuple[str, ...] = ('[', ']')


class IdentifierKind(BaseStrEnum):
    """Which identifier of a CmdbType a message is about"""
    FIELD = 'field'
    SECTION = 'section'


class TypeIdentifierError(BaseStrEnum):
    """
    Why a new field or section identifier is refused

    Attributes:
        BLANK: The identifier is empty or whitespace only - it can be addressed nowhere
        SURROUNDING_WHITESPACE: It starts or ends with whitespace, so it reads like another identifier
        FORBIDDEN_CHARACTER: It contains a character the object import template cannot read back
    """
    BLANK = "A {kind} identifier may not be blank"
    SURROUNDING_WHITESPACE = "The {kind} identifier '{name}' may not start or end with whitespace"
    FORBIDDEN_CHARACTER = (
        "The {kind} identifier '{name}' may not contain '[' or ']' - the object import template cannot read it back"
    )


# A type can break several structure rules at once; the findings are reported as one message, joined by this
STRUCTURE_ERROR_SEPARATOR: str = '; '

# Older type documents spell the external-link list 'external' instead of 'externals'; it is read as well
LEGACY_EXTERNALS_KEY: str = 'external'

# The pseudo-field an external link may name besides the declared fields - the object's own public_id
EXTERNAL_LINK_OBJECT_ID: str = 'object_id'

# One ``{}`` placeholder of an external link's href (``str.format`` syntax: an optional index or format spec inside)
EXTERNAL_LINK_PLACEHOLDER_PATTERN: str = r'\{[^{}]*\}'

# What stands in for each placeholder while the fixed part of an href is judged - a plain word, valid in any position
EXTERNAL_LINK_PLACEHOLDER_SAMPLE: str = 'x'


class ExternalLinkKey(BaseStrEnum):
    """
    Keys of one external link in a CmdbType's ``render_meta.externals`` (``TypeExternalLink``)

    NAME tells two links of one Type apart; HREF is the URL template whose ``{}`` placeholders take the values of
    FIELDS, in order; LABEL and ICON are what the object view shows. ``TypeExternalLink.from_data`` reads and
    ``to_json`` writes exactly these keys
    """
    NAME = 'name'
    HREF = 'href'
    LABEL = 'label'
    ICON = 'icon'
    FIELDS = 'fields'


class TypeSummaryKey(BaseStrEnum):
    """
    Keys of a CmdbType's ``render_meta.summary`` (``TypeSummary``): FIELDS, the field names the summary line shows
    """
    FIELDS = 'fields'


class TypeStructureError(BaseStrEnum):
    """
    Why a CmdbType's field / section structure is refused - by the type write routes and the type import alike
    """
    INVALID_FIELD_TYPES = 'Field(s) with an unknown type: {fields}. Allowed types: {allowed}'
    SECTION_FIELD_NOT_DEFINED = 'Section(s) reference field(s) the Type does not define: {names}'
    DUPLICATE_FIELD_NAMES = 'Duplicate field name(s): {names}'
    DUPLICATE_SECTION_NAMES = 'Duplicate section name(s): {names}'
    FIELD_IN_MULTIPLE_SECTIONS = 'Field(s) assigned to more than one section: {names}'
    MISSING_FIELD_NAMES = 'Field(s) without a name at position(s): {positions}'
    MISSING_FIELD_LABELS = 'Field(s) without a label: {names}'
    MISSING_SECTION_LABELS = 'Section(s) without a label: {names}'
    MULTIPLE_LOCATION_FIELDS = 'A Type may declare at most one location field, found: {names}'
    RESERVED_LOCATION_FIELD_NAME = (
        "The name '{reserved}' is reserved for the location field: {names} must either use the location type or "
        "another name"
    )
    MISSING_SECTION_NAMES = 'Section(s) without a name at position(s): {positions}'
    INVALID_SECTION_TYPES = 'Section(s) with an unknown type: {sections}. Allowed types: {allowed}'
    SUMMARY_FIELD_NOT_DEFINED = 'The summary references field(s) the Type does not define: {names}'
    EXTERNAL_FIELD_NOT_DEFINED = 'External link(s) reference field(s) the Type does not define: {names}'
    EXTERNAL_HREF_UNSAFE = 'External link(s) with an href that is no safe web address: {links}'
    ICON_FIELD_AS_TEXT = (
        'Icon field(s) cannot be shown in the summary line or filled into an external link - an icon is image data, '
        'not text: {names}'
    )
    SUMMARY_FIELD_REPEATED = 'The summary names field(s) more than once: {names}'
    BASE_FIELDS_MISSING = 'A {special_type} Type keeps its base field(s): {names}'
    BASE_FIELDS_KIND_CHANGED = 'The base field(s) of a {special_type} Type keep their type: {fields}'
    BASE_FIELDS_SETTINGS_CHANGED = 'The base field(s) of a {special_type} Type keep their settings: {fields}'
    BASE_FIELDS_IN_MULTI_DATA_SECTION = (
        'The base field(s) of a {special_type} Type may not be placed in a multi data section: {names}'
    )


class PersonSelectorError(BaseStrEnum):
    """
    Why a person selector definition (``FieldType.PERSON``) is refused - by the type writes, the type import and the
    section-template writes alike
    """
    SELECTABLE = "The person selector '{name}' must select {allowed}, each at most once and at least one of them"
    MULTIPLE = "The person selector '{name}' needs 'multiple' as true or false"
    DEFAULT = "The person selector '{name}' carries no default value"


class TypeReferencePlace(BaseStrEnum):
    """
    The three places of a CmdbType that name its fields without declaring them
    """
    SECTION = 'section'
    SUMMARY = 'summary'
    EXTERNAL = 'external'
