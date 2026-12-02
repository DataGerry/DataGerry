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
Helper methods for CmdbSectionTemplate routes

Request-payload validation and coercion helpers shared by the CmdbSectionTemplate CRUD routes, plus
the guards the update route applies to a stored template - its immutable properties, and the user sync's target
Types it is copied into. Each helper aborts with HTTP 400 on malformed
input so the route handlers can stay focused on orchestration.

**These helpers are the only validation the write routes have.** ``CmdbSectionTemplate.SCHEMA``
describes the document, not the request - the payload arrives as text, with ``fields`` JSON-encoded -
and nothing below the route consults it either: the manager builds the model and inserts its
``__dict__``. So what is checked here is what is true of a stored template
"""
import json
from typing import Any

from flask import abort

from cmdb.framework.access_rules.field_protection_rules import protection_problems
from cmdb.manager import ObjectsManager, SectionTemplatesManager, SettingsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.section_template_model.cmdb_section_template import CmdbSectionTemplate
from cmdb.models.type_model.section_type_enum import SectionType
from cmdb.models.user_model import CmdbUser
from cmdb.models.section_template_model.section_template_constants import (
    SECTION_TEMPLATE_TEXT_MAX_LENGTH,
    SECTION_TEMPLATE_WRITE_KEYS,
    SectionTemplateKey,
)
from cmdb.framework.object_field_value_rules import find_default_value_errors
from cmdb.framework.object_icon_values import store_icon_defaults
from cmdb.framework.field_pattern_rule import find_field_pattern_errors
from cmdb.framework.object_field_value_constants import FIELD_DEFAULT_ERROR_SEPARATOR
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.person_selector_rules import is_person_selector, person_selector_problems
from cmdb.framework.person_sync.sync_guards import (
    group_default_template_refusal,
    guarded_person_type_ids,
    template_change_refusal,
)
from cmdb.framework.person_sync.sync_settings import PersonSyncSettings, read_sync_settings
from cmdb.utils import str_to_bool

from cmdb.interface.rest_api.routes.framework_routes.cmdb_section_templates.section_templates_constants import (
    GLOBAL_TEMPLATE_DEMOTION_MESSAGE,
)
# -------------------------------------------------------------------------------------------------------------------- #


def strip_unknown_template_keys(params: dict[str, Any]) -> dict[str, Any]:
    """
    Keeps only the client-settable keys of a section-template write payload

    Everything outside ``SECTION_TEMPLATE_WRITE_KEYS`` is dropped instead of rejected, mirroring the
    ``purge_unknown`` behaviour of the Cerberus-validated write routes.

    **Dropping it is the point, not tidiness.** ``CmdbSectionTemplate.__init__`` takes ``**kwargs``
    and the manager inserts the instance's ``__dict__``, so any extra request parameter becomes a
    stored document key that the model's own SCHEMA does not declare - and ``to_json`` drops it on the
    way out, so it is invisible to every reader while surviving each later edit

    Args:
        params (dict[str, Any]): The raw request parameters

    Returns:
        dict[str, Any]: A new dict holding only the whitelisted keys
    """
    return {key: value for key, value in params.items() if key in SECTION_TEMPLATE_WRITE_KEYS}


def require_text(raw: Any, param_name: str) -> str:
    """
    Aborts 400 when a text parameter is blank or unusably long

    ``name`` and ``label`` are what a template is identified and rendered by, and the name is also the
    **propagation key** consuming types reference it by - and immutable once stored, so a blank one
    can never be repaired, only deleted. A length cap keeps a name that no UI can render out of that
    position in the first place

    Args:
        raw (Any): The raw parameter value
        param_name (str): The parameter's name, for the refusal message

    Raises:
        HTTPException: 400 when the value is not a non-blank string within the length cap

    Returns:
        str: The value, unchanged
    """
    if not isinstance(raw, str) or not raw.strip():
        abort(400, f"The '{param_name}' of a Section Template must not be empty!")

    if len(raw) > SECTION_TEMPLATE_TEXT_MAX_LENGTH:
        abort(400, f"The '{param_name}' of a Section Template must be at most "
                   f"{SECTION_TEMPLATE_TEXT_MAX_LENGTH} characters!")

    return raw


def guard_template_fields(fields: list[dict[str, Any]], stored_fields: list[dict[str, Any]] | None = None) -> None:
    """
    Aborts 400 when a field entry could not be used as a CmdbType field

    A template's fields are **inlined into every consuming CmdbType**, so an entry that is not a
    usable field definition becomes an unusable field on every one of them - past the type write
    routes, which is where such a shape would otherwise be refused. The three rules are the ones the
    type import applies to an uploaded field (``validate_type_structure``), plus uniqueness, which the
    type structure guard enforces on the other side of the propagation:

      - a non-blank ``name`` - it is the field's identifier, and an Object keys its value by it
      - a non-blank ``label`` - it is what the field is rendered as on every form and table
      - a known ``FieldType`` - the kind decides how the field is rendered and stored
      - a person selector's settings (``person_selector_rules``) - what it selects, one or several, no default
      - a default ``value`` that passes the field's own value rules (the text / textarea cap, the
        field's ``regex``) - it is inlined into every consuming type and written into their objects, so
        every new object would start from it
      - names unique within the template - two fields sharing one name make every read of that name
        ambiguous, and the type they are inlined into would be refused for it
      - a ``regex`` the browser and the server read alike (``field_pattern_rule``) - judged before the defaults,
        which are matched against it; on an update only the patterns the update adds or changes
      - the class and audit flag of each field as stored (``field_protection_rules``) - the Field Protection routes
        set them, and the stored ones are kept

    Args:
        fields (list[dict[str, Any]]): The parsed field list
        stored_fields (list[dict[str, Any]] | None): The stored template's fields on an update; None on a create

    Raises:
        HTTPException: 400 naming the first rule a field entry breaks
    """
    seen: set[str] = set()

    # A field's class and audit flag are set under Field Protection only - sent back as stored, kept
    protection: list[str] = protection_problems(fields, stored_fields or [])

    if protection:
        abort(400, FIELD_DEFAULT_ERROR_SEPARATOR.join(protection))

    for field in fields:
        name: Any = field.get(FieldKey.NAME.value)
        label: Any = field.get(FieldKey.LABEL.value)
        field_type: Any = field.get(FieldKey.TYPE.value)

        if not isinstance(name, str) or not name.strip():
            abort(400, "Every field of a Section Template needs a name!")

        if not isinstance(label, str) or not label.strip():
            abort(400, f"The field '{name}' of a Section Template needs a label!")

        if not FieldType.is_valid(field_type):
            abort(400, f"The field '{name}' of a Section Template declares the unknown type "
                       f"'{field_type}'!")

        if name in seen:
            abort(400, f"A field name has to be unique within a Section Template. Used more than "
                       f"once: {name}!")

        # Inlined into every consuming type, a person selector has to be one the type writes accept
        if is_person_selector(field) and person_selector_problems(field):
            abort(400, FIELD_DEFAULT_ERROR_SEPARATOR.join(person_selector_problems(field)))

        seen.add(name)

    # The object form and the object write read the pattern in two dialects - it has to mean the same to both
    pattern_errors: list[str] = find_field_pattern_errors(fields, stored_fields)

    if pattern_errors:
        abort(400, FIELD_DEFAULT_ERROR_SEPARATOR.join(pattern_errors))

    # A template field's default is inlined into every consuming type and written into their objects, so
    # it has to pass the field's own rules like any object value
    store_icon_defaults(fields)
    default_errors: dict[str, list[str]] = find_default_value_errors(fields)

    if default_errors:
        abort(400, FIELD_DEFAULT_ERROR_SEPARATOR.join(
            message for messages in default_errors.values() for message in messages
        ))


def require_params(params: dict[str, Any], keys: list[str]) -> None:
    """
    Aborts 400 when any of the required request parameters is missing

    Args:
        params (dict[str, Any]): The parsed request parameters
        keys (list[str]): The parameter names that must be present
    """
    missing: list[str] = [key for key in keys if key not in params]

    if missing:
        abort(400, f"Missing required parameter(s): {', '.join(missing)}")


def parse_json_fields(raw: Any) -> list[dict[str, Any]]:
    """
    Parses the JSON-encoded 'fields' parameter, aborting 400 on malformed input

    The shape is checked, not only the syntax: the value has to be a list of field objects, because
    that is what the template stores and what the propagation diffing walks. A bare JSON value such as
    ``"5"`` used to parse cleanly and be stored as the field list

    Args:
        raw (Any): The raw 'fields' parameter value (a JSON string)

    Returns:
        list[dict[str, Any]]: The decoded field list
    """
    try:
        fields: Any = json.loads(raw)
    except (TypeError, ValueError):
        abort(400, "The 'fields' parameter must be a valid JSON string!")

    if not isinstance(fields, list) or any(not isinstance(field, dict) for field in fields):
        abort(400, "The 'fields' parameter must be a JSON list of field objects!")

    return fields


def coerce_bool(raw: Any) -> bool:
    """
    Coerces a request parameter to a bool, aborting 400 on an unrecognised value

    Args:
        raw (Any): The raw parameter value ('true' / 'false' or a native bool)

    Returns:
        bool: The coerced boolean
    """
    try:
        return str_to_bool(raw)
    except ValueError:
        abort(400, "Boolean parameters must be 'true' or 'false'!")


def coerce_public_id(raw: Any) -> int:
    """
    Coerces the 'public_id' parameter to an int, aborting 400 when it is not numeric

    Args:
        raw (Any): The raw 'public_id' parameter value

    Returns:
        int: The integer public_id
    """
    try:
        return int(raw)
    except (TypeError, ValueError):
        abort(400, "The 'public_id' parameter must be an integer!")


def guard_section_template_update(current_template: CmdbSectionTemplate, params: dict[str, Any]) -> None:
    """
    Refuses an update that would change what a CmdbSectionTemplate is not allowed to change

    Three properties are immutable and a fourth may only change one way:

      - **predefined**: a predefined template is DataGerry-provided and propagated by the seeding code,
        so this route may neither edit one nor turn a template into one (or out of one)
      - **is_global**: a global template stays global. Consuming types claim a template by name and
        only a global one, so a demoted template would lose every claim on the types' next write, its
        usage count would read 0 and its delete would skip the consumers' clean-up. A non-global
        template may still be made global - nothing claims it yet, so nothing is orphaned
      - **type**: section and multi-data section are different shapes; a consuming type has the section
        inlined, so switching would leave every consumer holding the wrong kind
      - **name**: the name IS the propagation key. Consuming types reference the template by name
        (``global_template_ids``, ``get_types_using_template``), so a rename would silently orphan every
        one of them - the template would exist under its new name while the types keep the old one

    Args:
        current_template (CmdbSectionTemplate): The stored template being updated
        params (dict[str, Any]): The normalised request payload

    Raises:
        HTTPException: 400 when the template is predefined, an immutable property would change or a
            global template would become non-global
    """
    if current_template.predefined:
        abort(400, "A predefined SectionTemplate is not editable!")

    if current_template.predefined != params[SectionTemplateKey.PREDEFINED]:
        abort(400, "The 'predefined' property of a Section Template is not changable!")

    if current_template.is_global and not params[SectionTemplateKey.IS_GLOBAL]:
        abort(400, GLOBAL_TEMPLATE_DEMOTION_MESSAGE)

    if current_template.type != params[SectionTemplateKey.TYPE]:
        abort(400, "The 'type' of a Section Template is not changable!")

    if current_template.name != params[SectionTemplateKey.NAME]:
        abort(400, "The 'name' of a Section Template is not changable - it is what consuming types "
                   "reference it by!")


def guard_template_sync_targets(request_user: CmdbUser,
                                section_templates_manager: SectionTemplatesManager,
                                current_template: CmdbSectionTemplate,
                                params: dict[str, Any]) -> None:
    """
    Refuses a global template update that would make a Type the user sync writes persons into (a target, or one a
    linked person lives in) require an unfillable field - or the user group sync's default Type a field beyond the name
    and members

    A global template's update is copied into every Type carrying its section (``handle_section_template_changes``),
    past the Type routes' own guard - so it is judged here, before the template is written. Reads the sync settings
    for a global template only, and the consuming Types only while the sync writes into a Type or a group default is
    chosen

    Args:
        request_user (CmdbUser): The user making the request - names the tenant
        section_templates_manager (SectionTemplatesManager): Reads the Types using the template
        current_template (CmdbSectionTemplate): The stored template
        params (dict[str, Any]): The validated update payload, its ``fields`` parsed

    Raises:
        HTTPException: 400 naming the target Types and the fields
    """
    if not current_template.is_global:
        return

    settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, request_user)
    objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
    settings: PersonSyncSettings = read_sync_settings(settings_manager)
    targets: set[int] = guarded_person_type_ids(settings, objects_manager)
    group_default: int | None = settings.groups.default_type_id

    if not targets and group_default is None:
        return

    name: str = params[SectionTemplateKey.NAME]
    consuming_ids: set[int] = {
        a_type.public_id for a_type in section_templates_manager.get_types_using_template(name)
        if a_type.get_section(name) is not None
    }
    in_rows: bool = current_template.type == SectionType.MDS_SECTION.value
    refusal: str | None = (
        template_change_refusal(name, params[SectionTemplateKey.FIELDS], in_rows, sorted(consuming_ids & targets))
        or group_default_template_refusal(name, params[SectionTemplateKey.FIELDS], in_rows,
                                          group_default if group_default in consuming_ids else None)
    )

    if refusal:
        abort(400, refusal)
