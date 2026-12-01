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
The Field Rules of a placement change - a location move, a Rack member joining or leaving its Rack

A placement change writes only the object's location field (``ObjectsManager.set_location_field_for_objects``) and
records no edit. It is still a user's object write, so the Field Rules run on it like on every other one: a rule
triggered by the new placement sets its values, and a value the field would refuse refuses the placement.

Two halves, so nothing is written when a rule refuses:

- ``plan_placement_rules`` runs the rules on the object as the placement leaves it, BEFORE any write: 400 when a value
  is invalid, None when no rule changed anything (the placement then stays the plain field write it always was)
- ``write_placement_rules`` writes what the rules set, AFTER the placement: the object's fields, a bumped version and
  the edit stamp in one compare-and-swap write, then the EDIT change-log entry (with its ``rule_changes``) and the
  UPDATE webhook, like the object routes
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.manager import ObjectsManager
from cmdb.models.object_model import CmdbObject, CmdbObjectFieldKey, CmdbObjectKey
from cmdb.models.type_model.cmdb_type import CmdbType
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.user_model import CmdbUser
from cmdb.models.access_model import AccessControlPermission
from cmdb.framework.field_rules import apply_field_rules_or_refuse
from cmdb.framework.object_edit import PlannedEdit, build_edit_stamp, hand_over_object_writes, plan_object_edit
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper import (
    build_object_write_emitter,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_helper import PlacementTarget
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #

def placed_document(object_doc: dict[str, Any], parent: int | None) -> dict[str, Any]:
    """
    A copy of an object document as a placement leaves it - every location-kind field holding ``parent``

    The document twin of ``with_location_parent``; the field entries are copied, so the stored document is left as it
    was whatever is later written into the copy

    Args:
        object_doc (dict[str, Any]): The stored object document
        parent (int | None): The parent CmdbLocation id the placement stores; None clears it

    Returns:
        dict[str, Any]: The placed copy
    """
    fields: list[Any] = [
        {**entry, CmdbObjectFieldKey.VALUE.value: parent}
        if isinstance(entry, dict) and entry.get(CmdbObjectFieldKey.TYPE.value) == FieldType.LOCATION
        else dict(entry) if isinstance(entry, dict) else entry
        for entry in object_doc.get(CmdbObjectKey.FIELDS.value) or []
    ]

    return {**object_doc, CmdbObjectKey.FIELDS.value: fields}


def plan_placement_rules(request_user: CmdbUser, object_doc: dict[str, Any], object_type: CmdbType,
                         parent: int | None) -> PlannedEdit | None:
    """
    Runs the Field Rules on the object as a placement leaves it, before anything is written

    A placement that leaves the location field as it is changes nothing, so no rule runs on it

    Args:
        request_user (CmdbUser): The user placing the object
        object_doc (dict[str, Any]): The stored object document
        object_type (CmdbType): Its Type (the field definitions the rules read)
        parent (int | None): The parent CmdbLocation id the placement stores; None clears it

    Raises:
        HTTPException: 400 naming the rule whose value the field would refuse
        FieldRulesManagerGetError | ScopeResolutionError: When the rules or their scope cannot be read

    Returns:
        PlannedEdit | None: The edit to write after the placement (its ``rule_fields`` the object's fields with the
            placement and the rules' values); None when no rule changed anything
    """
    placed: dict[str, Any] = placed_document(object_doc, parent)

    if placed[CmdbObjectKey.FIELDS.value] == (object_doc.get(CmdbObjectKey.FIELDS.value) or []):
        return None

    rule_changes: list[dict[str, Any]] = apply_field_rules_or_refuse(request_user, object_doc, placed, object_type)

    return plan_object_edit(object_doc, placed, rule_changes) if rule_changes else None


def plan_target_placement_rules(request_user: CmdbUser, target: PlacementTarget,
                                parent: int | None) -> PlannedEdit | None:
    """
    ``plan_placement_rules`` for an object a location move validated - the object and its Type as the validation read
    them

    Args:
        request_user (CmdbUser): The user moving the object
        target (PlacementTarget): The object and its Type (from ``validate_object_location_move(s)``)
        parent (int | None): The parent CmdbLocation id the move stores; None removes the placement

    Raises:
        HTTPException: 400 naming the rule whose value the field would refuse
        CmdbObjectToJsonError: If the object cannot be serialised
        FieldRulesManagerGetError | ScopeResolutionError: When the rules or their scope cannot be read

    Returns:
        PlannedEdit | None: See ``plan_placement_rules``
    """
    return plan_placement_rules(request_user, CmdbObject.to_json(target.cmdb_object), target.object_type, parent)


def write_placement_rules(objects_manager: ObjectsManager, request_user: CmdbUser, object_id: int,
                          plan: PlannedEdit | None, object_type: CmdbType, comment: str) -> bool:
    """
    Writes what the Field Rules set on a placement, after the placement itself, and records the edit

    One partial write - the fields, the version and the edit stamp - landing only while the object still holds the
    version the rules were planned on (the placement itself bumps none): a concurrent edit in between keeps its
    values, and this write is logged as lost instead. The EDIT change-log entry and the UPDATE webhook follow,
    best-effort

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser): The user placing the object - credited as editor
        object_id (int): public_id of the placed object
        plan (PlannedEdit | None): The plan ``plan_placement_rules`` answered; None writes nothing
        object_type (CmdbType): The object's Type (the write guard)
        comment (str): The comment of the change-log entry

    Raises:
        ObjectsManagerUpdateError: If the write failed
        AccessDeniedError: If the caller may no longer UPDATE the object's Type

    Returns:
        bool: Whether the rules' values were written
    """
    if plan is None or plan.rule_fields is None:
        return False

    written: bool = objects_manager.update_object(
        object_id,
        {
            CmdbObjectKey.FIELDS.value: plan.rule_fields,
            CmdbObjectKey.VERSION.value: plan.version,
            **build_edit_stamp(request_user),
        },
        request_user,
        AccessControlPermission.UPDATE,
        partial=True,
        object_type=object_type,
        expected={CmdbObjectKey.VERSION.value: plan.before.version},
        stored_type_id=object_type.public_id,
    )

    if not written:
        LOGGER.warning("[write_placement_rules] Object ID:%s changed after its placement - the Field Rules' values "
                       "of the placement were not written", object_id)
        return False

    hand_over_object_writes(objects_manager, {object_id: plan}, build_object_write_emitter(request_user, comment))

    return True
