# DATAGERRY - OpenSource Enterprise CMDB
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
Enumeration of dict keys allowed inside a single field entry of a CmdbType field schema
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

class FieldKey(BaseStrEnum):
    """
    Enumeration of dict keys allowed inside a single field entry

    A field entry lives inside the 'fields' list of a CmdbType (or SpecialType) schema and describes
    one input shown to the user. Use these members instead of bare string literals when constructing
    or reading a field dict so a typo becomes an ImportError or AttributeError instead of a silently
    ignored key

    SUMMARIES only appears on a `FieldType.REFERENCE` field: it overrides, per referenced CmdbType,
    which summary fields and which summary line the renderer shows for that reference. Its entries are
    keyed by `NestedSummaryKey`.

    OPTION_TYPE only appears on a `FieldType.SELECT` field of a VIRTUAL section template, where the
    selectable values are CmdbExtendableOptions of that OptionType rather than the inline OPTIONS list
    a stored type's select carries. It tells the frontend which list to load and to extend through
    `POST /rest/extendable_options/`; no stored CmdbType field ever has it

    PROTECTION names the field class the field carries (a ``access.fieldClasses`` name, or the fixed ``system``): only
    a scope role granting that class writes it. AUDIT_RELEVANT flags a field Field Rules react to. Both are set through
    the Field Protection routes only - a type or template write keeps the stored values

    DEFAULT is a second spelling of the default value the form reads ahead of VALUE when it is set; a type or template
    write judges it by the field's value rules like VALUE

    SELECTABLE and MULTIPLE only appear on a `FieldType.PERSON` field: SELECTABLE lists the SpecialTypes whose
    objects may be selected (PERSON and / or PERSON_GROUP), MULTIPLE whether the value is a list of ids rather than
    one id
    """
    TYPE = 'type'
    NAME = 'name'
    LABEL = 'label'
    DESCRIPTION = 'description'
    REQUIRED = 'required'
    REGEX = 'regex'
    REF_TYPES = 'ref_types'
    OPTIONS = 'options'
    VALUE = 'value'
    DEFAULT = 'default'
    SUMMARIES = 'summaries'
    OPTION_TYPE = 'option_type'
    SELECTABLE = 'selectable'
    MULTIPLE = 'multiple'
    PROTECTION = 'protection'
    AUDIT_RELEVANT = 'audit_relevant'
