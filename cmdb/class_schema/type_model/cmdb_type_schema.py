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
Validation schema for CmdbType

A CmdbType defines the fields and sections from which its CmdbObjects are built
(collection ``framework.types``).

This module is the single source of the document's Cerberus validation schema,
consumed as CmdbType.SCHEMA.
"""
from typing import Any

from cmdb.class_schema.field_schema_helper import get_field_definition_rules
# -------------------------------------------------------------------------------------------------------------------- #

DEFAULT_VERSION = '1.0.0'

# -------------------------------------------------------------------------------------------------------------------- #

def get_cmdb_type_schema() -> dict[str, Any]:
    """
    Builds the Cerberus validation schema for a CmdbType document

    Returns:
        dict: Field name to Cerberus rule mapping, consumed as CmdbType.SCHEMA
    """
    # Imported inside the builder: the model layer imports this module, so a module-level import
    # would close the cycle (see the class_schema convention)
    # pylint: disable=import-outside-toplevel
    from cmdb.models.type_model.section_type_enum import SectionType
    from cmdb.models.type_model.type_constants import NESTED_SUMMARY_PREFIX_DEFAULT

    return {
        'public_id': {  # public_id of the CmdbType
            'type': 'integer'
        },
        'name': {  # Unique name of the CmdbType
            'type': 'string',
            'required': True,
            'regex': r'(\w+)-*(\w)([\w-]*)'  # kebab case validation,
        },
        'label': {  # Label of the CmdbType (visible by users)
            'type': 'string',
            'required': False
        },
        'author_id': {  # public_id of the CmdbUser who created this CmdbType
            'type': 'integer',
            'required': True
        },
        'editor_id': {  # public_id of the CmdbUser who last edited this CmdbType
            'type': 'integer',
            'nullable': True,
            'required': False
        },
        'creation_time': {  # The datetime when this CmdbType was created
            'type': 'dict',
            'nullable': True,
            'required': False
        },
        'last_edit_time': {  # The datetime when the last editing of this CmdbType occured
            'type': 'dict',
            'nullable': True,
            'required': False
        },
        'selectable_as_parent': {  # If True, this location is selectable as a parent location for other locations
            'type': 'boolean',
            'default': True
        },
        'uses_ports': {  # If True, CmdbObjects of this CmdbType may carry physical ports (Port Connectivity)
            'type': 'boolean',
            'default': False
        },
        # Server-owned: True while a saved update has not yet been applied to this CmdbType's objects,
        # locations and reports. Never accepted from a request - the write routes leave it out of their schema
        'alignment_pending': {
            'type': 'boolean',
            'required': False,
            'default': False
        },
        # Server-owned: True for a CmdbType the system created and depends on - it cannot be deleted. Never accepted
        # from a request - the write routes leave it out of their schema, an update and an import keep the stored one
        'system_type': {
            'type': 'boolean',
            'required': False,
            'default': False
        },
        # Position of the ports section among this CmdbType's sections (0 = first). Only meaningful
        # while 'uses_ports' is True - the write paths force it back to 0 when the flag is off
        'port_section_index': {
            'type': 'integer',
            'required': False,
            'min': 0,
            'default': 0
        },
        'global_template_ids': {  # The names of the global CmdbSectionTemplates used by this CmdbType
            'type': 'list',
            'required': False,
            'schema': {
                'type': 'string',
            }
        },
        'active': {  # If True, this CmdbType is active
            'type': 'boolean',
            'required': False,
            'default': True
        },
        'special_type': {  # The assigned SpecialType if any
            'type': 'string',
            'required': False,
            'nullable': True,
        },
        'fields': {
            'type': 'list',
            'required': False,
            'default': None,
            'schema': {
                'type': 'dict',
                'schema': {
                    "type": {
                        'type': 'string',  # Text, Password, Textarea, radio, select, date
                        'required': True
                    },
                    "required": {
                        'type': 'boolean',
                        'required': False
                    },
                    "name": {
                        'type': 'string',
                        'required': True
                    },
                    "label": {
                        'type': 'string',
                        'required': True
                    },
                    **get_field_definition_rules(),
                    # The field class and the audit flag - set through the Field Protection routes only
                    "protection": {
                        'type': 'string',
                        'required': False,
                        'nullable': True,
                    },
                    "audit_relevant": {
                        'type': 'boolean',
                        'required': False,
                    },
                    "default": {
                        'nullable': True,
                        'empty': True
                    },
                    # A person selector's settings - any shape here: the type structure rules judge them with a
                    # message naming the field (person_selector_rules), which a schema refusal could not
                    "selectable": {
                        'required': False,
                        'nullable': True,
                    },
                    "multiple": {
                        'required': False,
                        'nullable': True,
                    },
                    "ref_types": {
                        'type': 'list',  # List of public_id of type
                        'required': False,
                        'empty': True,
                        'schema': {
                            'type': ['integer', 'list'],
                        }
                    },
                    "summaries": {
                        'type': 'list',
                        'empty': True,
                        'schema': {
                            'type': 'dict',
                            'schema': {
                                "type_id": {
                                    'type': 'integer',
                                    'required': True
                                },
                                "line": {
                                    'type': 'string',
                                    # enter curved brackets for field interpolation example: Customer IP {}
                                    'required': True
                                },
                                "label": {
                                    'type': 'string',
                                    'required': True
                                },
                                "fields": {  # List of field names
                                    'type': 'list',
                                    'empty': True,
                                    'default': [],
                                },
                                "icon": {
                                    'type': 'string',  # Free Font Awesome example: 'fa fa-cube'
                                    'required': True
                                },
                                "prefix": {
                                    'type': 'boolean',
                                    'required': False,
                                    'default': NESTED_SUMMARY_PREFIX_DEFAULT
                                }
                            }
                        }
                    }
                }
            },
        },
        'version': {
            'type': 'string',
            'default': DEFAULT_VERSION
        },
        'description': {
            'type': 'string',
            'nullable': True,
            'empty': True
        },
        'render_meta': {
            'type': 'dict',
            'allow_unknown': False,
            'schema': {
                'icon': {
                    'type': 'string',
                    'nullable': True
                },
                'sections': {
                    'type': 'list',
                    'schema': {
                        'type': 'dict',
                        'schema': {
                            "type": {  # The section kind - one of the SectionType members
                                'type': 'string',
                                'required': True,
                                # A kind outside the enum is refused here for the same reason the
                                # type IMPORT refuses it: a mistyped 'multi-data-section' is stored
                                # as a section of its own kind, read back as a plain section, and
                                # its fields are then no multi-data fields at all - silently, and
                                # only visible once an Object of the Type stores no rows for it
                                'allowed': [member.value for member in SectionType]
                            },
                            "name": {
                                'type': 'string',
                                'required': True
                            },
                            "label": {
                                'type': 'string',
                                'required': True
                            },
                            "hidden_fields": {
                                'type': 'list',
                                'required': False
                            },
                            "reference": {
                                'type': 'dict',
                                'empty': True,
                                'schema': {
                                    "type_id": {
                                        'type': 'integer',
                                        'required': True
                                    },
                                    "section_name": {
                                        'type': 'string',
                                        'required': True
                                    },
                                    'selected_fields': {
                                        'type': 'list',
                                        'empty': True
                                    }
                                }
                            },
                            'fields': {
                                'type': 'list',
                                'empty': True,
                            }
                        }
                    },
                    'empty': True
                },
                'externals': {
                    'type': 'list',
                    'schema': {
                        'type': 'dict',
                        'schema': {
                            'name': {
                                'type': 'string',
                                'required': True,
                                'empty': False,
                                'nullable': False,
                            },
                            'href': {
                                'type': 'string',  # enter curved brackets for field interpolation example: Field {}
                                'required': True
                            },
                            'label': {
                                'type': 'string',
                                'required': True,
                                'empty': False,
                                'nullable': False,
                            },
                            'icon': {
                                'type': 'string',
                                'required': True
                            },
                            'fields': {
                                'type': 'list',
                                'schema': {
                                    'type': 'string',
                                    'required': False
                                },
                                'empty': True,
                                'nullable': True,
                            }
                        }
                    },
                    'empty': True,
                },
                'summary': {
                    'type': 'dict',
                    'schema': {
                        'fields': {
                            'type': 'list',
                            'schema': {
                                'type': 'string',
                                'required': False
                            },
                            'empty': True,
                        }
                    },
                    'empty': True
                }
            }
        },
        'ci_explorer_label': {  # Stores the name of the field which should be used as the Label in the CI Explorer
            'type': 'string',
            'required': False,
            'nullable': True,
            'empty': True,
        },
        'ci_explorer_color': {  # Stores the color which should be used in the CI Explorer representation
            'type': 'string',
            'required': False,
            'nullable': True,
            'empty': True,
        },
    }
