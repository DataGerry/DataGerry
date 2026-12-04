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
Provides all CmdbType relevant classes
"""
from .cmdb_type import CmdbType
from .type_reference import TypeReference
from .type_external_link import TypeExternalLink
from .type_field_section import TypeFieldSection
from .type_reference_section import TypeReferenceSection
from .type_multi_data_section import TypeMultiDataSection
from .type_summary import TypeSummary
from .type_render_meta import TypeRenderMeta
from .field_type_enum import FieldType
from .section_type_enum import SectionType
from .field_key_enum import FieldKey
from .section_key_enum import SectionKey
from .section_reference_key_enum import SectionReferenceKey
from .type_reference_key_enum import TypeReferenceKey
from .type_schema_key_enum import TypeSchemaKey
from .type_constants import (
    DG_LOCATION_FIELD_NAME,
    LEGACY_ACL_KEY,
    DEFAULT_PORT_SECTION_INDEX,
    MIN_PORT_SECTION_INDEX,
    TEXT_VALUE_MAX_LENGTH,
    TEXTAREA_VALUE_MAX_LENGTH,
    LINK_VALUE_MAX_LENGTH,
    ICON_MAX_BYTES,
    ICON_MAX_SIDE,
    ICON_MAX_SOURCE_PIXELS,
    ICON_MAX_UPLOAD_BYTES,
    FIELD_VALUE_MAX_LENGTHS,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'CmdbType',
    'TypeReference',
    'TypeExternalLink',
    'TypeFieldSection',
    'TypeReferenceSection',
    'TypeMultiDataSection',
    'TypeSummary',
    'TypeRenderMeta',
    'FieldType',
    'SectionType',
    'FieldKey',
    'SectionKey',
    'SectionReferenceKey',
    'TypeReferenceKey',
    'TypeSchemaKey',
    'DG_LOCATION_FIELD_NAME',
    'LEGACY_ACL_KEY',
    'DEFAULT_PORT_SECTION_INDEX',
    'MIN_PORT_SECTION_INDEX',
    'TEXT_VALUE_MAX_LENGTH',
    'TEXTAREA_VALUE_MAX_LENGTH',
    'LINK_VALUE_MAX_LENGTH',
    'ICON_MAX_BYTES',
    'ICON_MAX_SIDE',
    'ICON_MAX_SOURCE_PIXELS',
    'ICON_MAX_UPLOAD_BYTES',
    'FIELD_VALUE_MAX_LENGTHS',
]
