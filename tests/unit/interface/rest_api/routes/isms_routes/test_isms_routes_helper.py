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
Unit tests for the shared ISMS route helpers in isms_routes_helper.

Pure tests driven against MagicMock managers: ``abort_if_isms_cap_reached`` (the 400 once a bounded
ISMS collection is full), ``extract_bulk_delete_ids`` (the batch cap), ``bulk_delete_reporting_in_use``
(one read, one delete_many, an item referenced meanwhile put back) and ``update_multiple_items`` (the
all-or-nothing bulk update: every item judged by the write schema first, every reason named in one 400,
then one bulk write undone on failure), plus the RiskAssessment required-field guard - which is where the
"name every missing field at once" behaviour is asserted, since through HTTP the Cerberus schema already
rejects four of the five before the guard is reached.

``abort_on_unknown_assessed_objects`` + ``readable_object_filter`` + ``assessed_object_changed`` - the assessed
object of a RiskAssessment write: a missing and a hidden object the same 400, a group by existence, the types read
only for an OBJECT, the update judging only a changed object.

``abort_on_unknown_implementation_states`` - the IMPLEMENTATION_STATE check every ISMS write naming a state runs:
null skipped, one read for every id, an option of another list unknown, a failed read its own 400.

Also the manager-error message helpers (``manager_error_message(s)``, which fill an entity's labels and
leave ``{public_id}`` for the route decorator) and ``require_created_item`` (the 500 when an insert
cannot read back its own write).
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.class_schema.write_schema_helper import build_write_schema
from cmdb.models.isms_model import IsmsControlMeasureAssignment, IsmsRiskClass
from cmdb.interface.rest_api.routes.isms_routes import isms_routes_constants, isms_routes_helper
from cmdb.manager.manager_provider_model import ManagerType
from cmdb.models.extendable_option_model.option_type_enum import OptionType
from cmdb.errors.manager.extendable_options_manager import ExtendableOptionsManagerGetError
from cmdb.errors.manager import BaseManagerGetError, BaseManagerInitError
from cmdb.models.object_group_model import ObjectReferenceType
from cmdb.models.access_model import ScopeOperation
from cmdb.errors.manager.threat_manager import THREAT_MANAGER_ERRORS
from cmdb.interface.rest_api.routes.isms_routes.isms_routes_constants import (
    ASSESSED_OBJECT_LOOKUP_FAILED_MSG,
    UNKNOWN_ASSESSED_OBJECT_GROUPS_MSG,
    UNKNOWN_ASSESSED_OBJECTS_MSG,
    CONTROL_MEASURE_LOOKUP_FAILED_MSG,
    IMPLEMENTATION_STATE_LOOKUP_FAILED_MSG,
    OPTION_LOOKUP_FAILED_MSG,
    RISK_CATEGORY_OPTION,
    THREAT_VULNERABILITY_SOURCE_OPTION,
    UNKNOWN_IMPLEMENTATION_STATES_MSG,
    UNKNOWN_OPTIONS_MSG,
    ISMS_CAP_REACHED_MSG,
    UNKNOWN_CONTROL_MEASURES_MSG,
    UNKNOWN_RISKS_MSG,
    MAX_ISMS_BULK_DELETE_ITEMS,
    ISMS_LIKELIHOODS_LABEL,
    MAX_ISMS_SCALE_ENTRIES,
    REQUIRED_RISK_ASSESSMENT_FIELDS,
    RISK_CLASS_LABEL,
    THREAT_LABEL,
    VULNERABILITY_LABEL,
    IsmsEntityLabel,
    IsmsManagerErrorMessage,
)
from cmdb.interface.rest_api.routes.isms_routes.isms_routes_helper import (
    abort_if_isms_cap_reached,
    abort_on_unknown_control_measures,
    abort_on_unknown_assessed_objects,
    abort_on_unknown_implementation_states,
    abort_on_unknown_options,
    abort_on_unknown_risks,
    assessed_object_changed,
    readable_object_filter,
    bulk_delete_reporting_in_use,
    duplicate_bulk_ids,
    extract_bulk_delete_ids,
    get_missing_risk_assessment_fields,
    guard_required_risk_assessment_fields,
    manager_error_message,
    manager_error_messages,
    read_assessment_assignments,
    require_created_item,
    update_multiple_items,
)
# -------------------------------------------------------------------------------------------------------------------- #

ID_A: int = 11
ID_B: int = 12
ID_C: int = 13
# The id a bool would alias in Python: True == 1
TRUE_ALIASED_ID: int = 1
MISSING_ID: int = 99
ASSESSMENT_ID: int = 41
ASSIGNMENT_ID: int = 42
# A message no constant has, to tell the caller's message from any default
CALLER_MESSAGE: str = 'the caller names its own step'


PUBLIC_ID_PLACEHOLDER: str = '{public_id}'
ENTITY_PLACEHOLDERS: tuple[str, ...] = ('{entity}', '{entities}')
# The one verb form every failure message shares; the refusal is phrased as a rule instead
FAILURE_PREFIX: str = 'Failed to '
REFUSALS: frozenset[IsmsManagerErrorMessage] = frozenset({
    IsmsManagerErrorMessage.USED_BY_RISKS,
    IsmsManagerErrorMessage.USED_BY_ASSIGNMENTS,
    IsmsManagerErrorMessage.USED_BY_ASSESSMENTS,
})
# Templates addressing one stored item carry its id
ID_TEMPLATES: frozenset[IsmsManagerErrorMessage] = frozenset({
    IsmsManagerErrorMessage.GET,
    IsmsManagerErrorMessage.UPDATE,
    IsmsManagerErrorMessage.DELETE,
    IsmsManagerErrorMessage.USED_BY_RISKS,
    IsmsManagerErrorMessage.USED_BY_ASSIGNMENTS,
    IsmsManagerErrorMessage.USED_BY_ASSESSMENTS,
    # A RiskAssessment update's assignment diff: the id is the RiskAssessment's, the one stored item the route names
    IsmsManagerErrorMessage.ASSIGNMENT_INSERT_UNDONE,
    IsmsManagerErrorMessage.ASSIGNMENT_UPDATE_UNDONE,
    IsmsManagerErrorMessage.ASSIGNMENT_DELETE_UNDONE,
})
ALL_LABELS: list[IsmsEntityLabel] = [
    value for value in vars(isms_routes_constants).values() if isinstance(value, IsmsEntityLabel)
]


class _FirstError(Exception):
    """One manager error class."""


class _SecondError(Exception):
    """Another, mapped to a different template."""


def _counting_manager(count: int) -> MagicMock:
    """A manager whose collection holds ``count`` documents."""
    manager = MagicMock()
    manager.count_documents.return_value = count

    return manager


class TestAbortIfIsmsCapReached:
    """``abort_if_isms_cap_reached`` refuses a create once the collection holds ``cap`` entries."""

    @pytest.mark.parametrize('count', [MAX_ISMS_SCALE_ENTRIES, MAX_ISMS_SCALE_ENTRIES + 1], ids=['at', 'over'])
    def test_a_full_collection_is_a_400_naming_cap_and_entity(self, count: int) -> None:
        """A business rule, not a missing right - so 400, never 403"""
        with pytest.raises(HTTPException) as exc_info:
            abort_if_isms_cap_reached(_counting_manager(count), MAX_ISMS_SCALE_ENTRIES, ISMS_LIKELIHOODS_LABEL)

        assert exc_info.value.code == HTTPStatus.BAD_REQUEST
        assert exc_info.value.description == ISMS_CAP_REACHED_MSG.format(cap=MAX_ISMS_SCALE_ENTRIES,
                                                                          entity_label=ISMS_LIKELIHOODS_LABEL)

    def test_one_below_the_cap_passes(self) -> None:
        """The last free slot can still be filled"""
        manager = _counting_manager(MAX_ISMS_SCALE_ENTRIES - 1)

        abort_if_isms_cap_reached(manager, MAX_ISMS_SCALE_ENTRIES, ISMS_LIKELIHOODS_LABEL)  # must not raise

        manager.count_documents.assert_called_once_with()

    def test_a_failed_count_is_its_own_500(self) -> None:
        """A failed database call, answered here - never the route's 500, never another step's message"""
        manager = MagicMock()
        manager.count_documents.side_effect = BaseManagerGetError('count failed')

        with pytest.raises(HTTPException) as exc_info:
            abort_if_isms_cap_reached(manager, MAX_ISMS_SCALE_ENTRIES, ISMS_LIKELIHOODS_LABEL)

        assert exc_info.value.code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert exc_info.value.description == IsmsManagerErrorMessage.CAP_CHECK.value.format(
            entities=ISMS_LIKELIHOODS_LABEL,
        )

    def test_any_other_count_failure_is_not_answered_here(self) -> None:
        """Only the count's own error is a 400 - a bug reaches the route's 500"""
        manager = MagicMock()
        manager.count_documents.side_effect = KeyError('bug')

        with pytest.raises(KeyError):
            abort_if_isms_cap_reached(manager, MAX_ISMS_SCALE_ENTRIES, ISMS_LIKELIHOODS_LABEL)


def _holding_manager(stored_ids: set[int]) -> MagicMock:
    """A manager whose collection holds ``stored_ids``; find answers the ones asked for"""
    manager = MagicMock()
    manager.exceptions = THREAT_MANAGER_ERRORS
    manager.find.side_effect = lambda criteria: [
        {'public_id': public_id} for public_id in sorted(criteria['public_id']['$in']) if public_id in stored_ids
    ]

    return manager


class TestBulkDeleteReportingInUse:
    """``bulk_delete_reporting_in_use`` deletes the unused subset and reports both lists sorted."""

    def test_deletes_unused_skips_in_use(self) -> None:
        """In-use ids are never deleted; the rest go in ONE delete_many and both lists are sorted."""
        manager = _holding_manager({ID_A, ID_B, ID_C})

        result = bulk_delete_reporting_in_use(manager, [ID_C, ID_A, ID_B], lambda ids: {ID_B} & set(ids))

        manager.delete_many.assert_called_once_with({'public_id': {'$in': [ID_A, ID_C]}})
        assert result == {'successfully': [ID_A, ID_C], 'in_use': [ID_B]}

    def test_non_existent_id_not_reported_deleted(self) -> None:
        """An id the read does not find is neither deleted nor reported."""
        manager = _holding_manager({ID_A})

        result = bulk_delete_reporting_in_use(manager, [ID_A, MISSING_ID], lambda ids: set())

        manager.delete_many.assert_called_once_with({'public_id': {'$in': [ID_A]}})
        assert result == {'successfully': [ID_A], 'in_use': []}

    def test_all_in_use_deletes_nothing(self) -> None:
        """When every requested id is in use, nothing is read or deleted."""
        manager = _holding_manager({ID_A, ID_B})

        result = bulk_delete_reporting_in_use(manager, [ID_A, ID_B], set)

        manager.find.assert_not_called()
        manager.delete_many.assert_not_called()
        assert result == {'successfully': [], 'in_use': [ID_A, ID_B]}

    def test_mixed_deleted_in_use_and_missing(self) -> None:
        """One batch with an unused-existing (A), an in-use (B) and an unused-missing (C) id partitions cleanly."""
        manager = _holding_manager({ID_A, ID_B})

        result = bulk_delete_reporting_in_use(manager, [ID_A, ID_B, ID_C], lambda ids: {ID_B} & set(ids))

        manager.delete_many.assert_called_once_with({'public_id': {'$in': [ID_A]}})
        assert result == {'successfully': [ID_A], 'in_use': [ID_B]}

    def test_an_item_referenced_meanwhile_is_put_back(self) -> None:
        """The second usage query finds A referenced after the delete: A is re-inserted and reported in use."""
        manager = _holding_manager({ID_A, ID_C})
        answers = iter([set(), {ID_A}])

        result = bulk_delete_reporting_in_use(manager, [ID_A, ID_C], lambda ids: next(answers))

        manager.insert_many.assert_called_once_with([{'public_id': ID_A}], skip_public=True)
        assert result == {'successfully': [ID_C], 'in_use': [ID_A]}


class TestExtractBulkDeleteIds:
    """``extract_bulk_delete_ids`` parses the selection and refuses one past the batch cap."""

    def test_a_selection_at_the_cap_is_parsed(self) -> None:
        """Exactly MAX_ISMS_BULK_DELETE_ITEMS ids are fine."""
        segment = ','.join(str(public_id) for public_id in range(1, MAX_ISMS_BULK_DELETE_ITEMS + 1))

        assert len(extract_bulk_delete_ids(segment, THREAT_LABEL)) == MAX_ISMS_BULK_DELETE_ITEMS

    def test_a_selection_past_the_cap_is_a_400(self) -> None:
        """One more is refused, naming the entity."""
        segment = ','.join(str(public_id) for public_id in range(1, MAX_ISMS_BULK_DELETE_ITEMS + 2))

        with pytest.raises(HTTPException) as excinfo:
            extract_bulk_delete_ids(segment, THREAT_LABEL)

        assert excinfo.value.code == HTTPStatus.BAD_REQUEST
        assert THREAT_LABEL.plural in excinfo.value.description


RISK_CLASS_WRITE_SCHEMA: dict[str, Any] = build_write_schema(IsmsRiskClass.SCHEMA)
BULK_MAX_ITEMS: int = 3


def _risk_class(public_id: Any, **overrides: Any) -> dict[str, Any]:
    """A whole IsmsRiskClass as the frontend sends it back: the list read's nulls included"""
    item: dict[str, Any] = {'public_id': public_id, 'name': f'class-{public_id}', 'color': '#00ff00',
                            'sort': 0, 'description': None}
    item.update(overrides)

    return item


def _stored_manager(existing_ids: list[int]) -> MagicMock:
    """A manager whose find_all and get_one_by answer the stored risk classes of the given ids"""
    stored: dict[int, dict[str, Any]] = {public_id: _risk_class(public_id, name='stored') for public_id in existing_ids}
    manager = MagicMock()
    manager.find_all.return_value = list(stored.values())
    manager.get_one_by.side_effect = lambda criteria: stored.get(criteria['public_id'])

    return manager


def _bulk_update(manager: MagicMock, data: Any, max_items: int = BULK_MAX_ITEMS) -> list[dict[str, Any]]:
    """Runs the helper with the real risk-class model and write schema"""
    return update_multiple_items(manager, IsmsRiskClass, data, RISK_CLASS_WRITE_SCHEMA, RISK_CLASS_LABEL, max_items)


def _refusal(manager: MagicMock, data: Any, max_items: int = BULK_MAX_ITEMS) -> HTTPException:
    """The 400 a refused bulk update raises, after asserting nothing was written"""
    with pytest.raises(HTTPException) as raised:
        _bulk_update(manager, data, max_items)

    assert raised.value.code == HTTPStatus.BAD_REQUEST
    manager.bulk_write.assert_not_called()

    return raised.value


class TestUpdateMultipleItems:
    """``update_multiple_items`` judges every item first, then writes them all in one bulk write"""

    def test_every_item_is_written_in_one_ordered_bulk_write(self) -> None:
        """One existence read, one write, one success entry per item in request order"""
        manager = _stored_manager([ID_A, ID_B])

        results = _bulk_update(manager, [_risk_class(ID_B, sort=0), _risk_class(ID_A, sort=1)])

        assert results == [{'public_id': ID_B, 'status': 'success'}, {'public_id': ID_A, 'status': 'success'}]
        manager.find_all.assert_called_once_with(criteria={'public_id': {'$in': [ID_B, ID_A]}})
        manager.get_item.assert_not_called()
        manager.update_item.assert_not_called()
        operations = manager.bulk_write.call_args.args[0]
        assert [(op._filter, op._doc['$set']['sort']) for op in operations] == [  # pylint: disable=protected-access
            ({'public_id': ID_B}, 0), ({'public_id': ID_A}, 1),
        ]

    def test_the_written_document_is_the_models_serialisation(self) -> None:
        """Unknown keys are purged, the id comes from the item, a left-out optional key is stored as null"""
        manager = _stored_manager([ID_A])
        item = {'public_id': ID_A, 'name': 'High', 'color': '#ff0000', 'ui_state': 'dragging'}

        _bulk_update(manager, [item])

        written = manager.bulk_write.call_args.args[0][0]._doc['$set']  # pylint: disable=protected-access
        assert written == {'public_id': ID_A, 'name': 'High', 'color': '#ff0000', 'sort': None, 'description': None}

    def test_the_entitys_own_check_sees_the_validated_items_before_the_write(self) -> None:
        """Called with (public_id, document) pairs after every other check, ahead of the bulk write"""
        manager = _stored_manager([ID_A])
        seen: list[Any] = []

        update_multiple_items(manager, IsmsRiskClass, [_risk_class(ID_A, sort=0)], RISK_CLASS_WRITE_SCHEMA,
                              RISK_CLASS_LABEL, BULK_MAX_ITEMS,
                              check_documents=lambda documents: seen.append(
                                  ([public_id for public_id, _ in documents], manager.bulk_write.called)))

        assert seen == [([ID_A], False)]
        manager.bulk_write.assert_called_once()

    def test_the_entitys_own_check_refuses_and_nothing_is_written(self) -> None:
        """Its 400 is the request's"""
        manager = _stored_manager([ID_A])

        def _refuse(_documents: Any) -> None:
            raise HTTPException(description='refused by the entity')

        with pytest.raises(HTTPException):
            update_multiple_items(manager, IsmsRiskClass, [_risk_class(ID_A, sort=0)], RISK_CLASS_WRITE_SCHEMA,
                                  RISK_CLASS_LABEL, BULK_MAX_ITEMS, check_documents=_refuse)

        manager.bulk_write.assert_not_called()

    def test_the_entitys_own_check_is_not_reached_by_an_invalid_body(self) -> None:
        """The generic refusals come first"""
        check = MagicMock()

        with pytest.raises(HTTPException):
            update_multiple_items(_stored_manager([]), IsmsRiskClass, [_risk_class(ID_A, sort=0)],
                                  RISK_CLASS_WRITE_SCHEMA, RISK_CLASS_LABEL, BULK_MAX_ITEMS, check_documents=check)

        check.assert_not_called()

    def test_an_empty_list_writes_nothing(self) -> None:
        """Nothing to do is not an error"""
        manager = MagicMock()

        assert _bulk_update(manager, []) == []
        manager.find_all.assert_not_called()
        manager.bulk_write.assert_not_called()

    @pytest.mark.parametrize('body', [{'public_id': ID_A}, None, 'items'], ids=['object', 'none', 'string'])
    def test_a_body_that_is_not_a_list_is_refused(self, body: Any) -> None:
        """Named with the entity's real plural"""
        refusal = _refusal(MagicMock(), body)

        assert refusal.description == 'The request body must be a list of RiskClasses!'

    def test_more_items_than_allowed_are_refused(self) -> None:
        """The cap is checked before any item is judged"""
        manager = MagicMock()
        refusal = _refusal(manager, [_risk_class(ID_A)] * (BULK_MAX_ITEMS + 1))

        assert refusal.description == (
            f'At most {BULK_MAX_ITEMS} RiskClasses can be updated at once, but {BULK_MAX_ITEMS + 1} were sent!'
        )
        manager.find_all.assert_not_called()

    def test_exactly_the_cap_is_accepted(self) -> None:
        """The cap itself is allowed"""
        ids = [ID_A, ID_B, ID_C]

        assert len(_bulk_update(_stored_manager(ids), [_risk_class(i) for i in ids])) == BULK_MAX_ITEMS

    def test_every_invalid_item_is_named_and_nothing_is_written(self) -> None:
        """One bad item refuses the whole list, and the refusal names each reason with its position"""
        manager = _stored_manager([ID_A, ID_B])
        refusal = _refusal(manager, [
            _risk_class(ID_A, name=123),
            'not an item',
            _risk_class(ID_B, color='', sort='first'),
        ])

        assert refusal.description == (
            'No RiskClasses were updated, because some items are invalid: '
            f'item #1 (public_id {ID_A}): name: must be of string type'
            ' | item #2 is not an object'
            f' | item #3 (public_id {ID_B}): color: empty values not allowed; sort: must be of integer type'
        )
        manager.find_all.assert_not_called()

    def test_a_missing_required_key_is_named(self) -> None:
        """A whole object is required, as on the single update"""
        item = _risk_class(ID_A)
        del item['color']

        assert 'color: required field' in _refusal(_stored_manager([ID_A]), [item]).description

    @pytest.mark.parametrize('public_id', [None, True, str(ID_A), float(ID_A), [ID_A]],
                             ids=['missing', 'bool', 'string', 'float', 'list'])
    def test_an_item_without_an_integer_id_is_refused(self, public_id: Any) -> None:
        """A bool too: True == 1 in Python, but MongoDB would not match it against the stored id"""
        item = _risk_class(public_id)

        if public_id is None:
            del item['public_id']

        refusal = _refusal(_stored_manager([TRUE_ALIASED_ID, ID_A]), [_risk_class(ID_B), item])

        assert refusal.description.endswith('item #2 has no integer public_id')

    def test_an_id_sent_twice_is_refused(self) -> None:
        """Last-one-wins is no order anybody chose"""
        manager = _stored_manager([ID_A, ID_B])
        refusal = _refusal(manager, [_risk_class(ID_A), _risk_class(ID_B), _risk_class(ID_A)])

        assert refusal.description == (
            f'No RiskClasses were updated, because these ids are sent more than once: [{ID_A}]'
        )
        manager.find_all.assert_not_called()

    def test_an_unknown_id_is_refused(self) -> None:
        """Every missing id named, ascending"""
        manager = _stored_manager([ID_A])
        refusal = _refusal(manager, [_risk_class(MISSING_ID), _risk_class(ID_A), _risk_class(ID_C)])

        assert refusal.description == (
            f'No RiskClasses were updated, because these ids do not exist: [{ID_C}, {MISSING_ID}]'
        )

    def test_a_failed_write_is_undone_and_re_raised(self) -> None:
        """Every item goes back to its snapshot; the request fails with the error the write hit"""
        manager = _stored_manager([ID_A, ID_B])
        manager.bulk_write.side_effect = RuntimeError('write failed')

        with pytest.raises(RuntimeError, match='write failed'):
            _bulk_update(manager, [_risk_class(ID_A), _risk_class(ID_B)])

        restored = sorted(call.args[0] for call in manager.replace.call_args_list)
        assert restored == [ID_A, ID_B]
        assert manager.replace.call_args_list[0].args[1]['name'] == 'stored'


class TestDuplicateBulkIds:
    """``duplicate_bulk_ids`` names each repeated id once"""

    def test_distinct_ids_have_no_duplicates(self) -> None:
        """All distinct"""
        assert duplicate_bulk_ids([ID_A, ID_B]) == []

    def test_each_repeat_is_named_once_ascending(self) -> None:
        """Three of one, two of another"""
        assert duplicate_bulk_ids([ID_B, ID_A, ID_B, ID_A, ID_B]) == [ID_A, ID_B]


# -------------------------------------------------------------------------------------------------------------------- #
#                                        RiskAssessment required-field guard                                           #
# -------------------------------------------------------------------------------------------------------------------- #
def _complete_risk_assessment() -> dict:
    """Builds a payload carrying a value for every mandatory RiskAssessment field."""
    return {
        'risk_id': 1,
        'object_id_ref_type': 'OBJECT',
        'object_id': 2,
        'risk_owner_id': 3,
        'risk_assessment_date': {'$date': 1600000000000},
    }


class TestGetMissingRiskAssessmentFields:
    """Which mandatory fields a payload fails to supply."""

    def test_a_complete_payload_reports_nothing(self) -> None:
        """Every mandatory field filled means no complaint."""
        assert get_missing_risk_assessment_fields(_complete_risk_assessment()) == []

    def test_optional_lifecycle_fields_are_not_required(self) -> None:
        """The treatment / audit blocks may be absent or null - they belong to later stages."""
        payload = _complete_risk_assessment()
        payload.update({
            'risk_treatment_option': None,
            'implementation_status': None,
            'audit_done_date': None,
            'auditor_id': None,
            'risk_assessor_id': None,
        })

        assert get_missing_risk_assessment_fields(payload) == []

    @pytest.mark.parametrize('field_name', list(REQUIRED_RISK_ASSESSMENT_FIELDS))
    def test_an_absent_field_is_reported(self, field_name: str) -> None:
        """A key that is not sent at all is missing."""
        payload = _complete_risk_assessment()
        payload.pop(field_name)

        assert get_missing_risk_assessment_fields(payload) == [field_name]

    @pytest.mark.parametrize('field_name', list(REQUIRED_RISK_ASSESSMENT_FIELDS))
    def test_a_null_field_is_reported(self, field_name: str) -> None:
        """A key sent as null is missing too (the schema still allows null for risk_owner_id)."""
        payload = _complete_risk_assessment()
        payload[field_name] = None

        assert get_missing_risk_assessment_fields(payload) == [field_name]

    @pytest.mark.parametrize('empty_value', ['', [], {}])
    def test_an_empty_value_is_reported(self, empty_value: object) -> None:
        """An empty date object is as unusable as no date at all."""
        payload = _complete_risk_assessment()
        payload['risk_assessment_date'] = empty_value

        assert get_missing_risk_assessment_fields(payload) == ['risk_assessment_date']

    def test_a_zero_id_is_not_treated_as_missing(self) -> None:
        """Only None / empty containers count - a 0 is a value, and the schema rejects it separately."""
        payload = _complete_risk_assessment()
        payload['object_id'] = 0

        assert get_missing_risk_assessment_fields(payload) == []

    def test_every_missing_field_is_reported_in_schema_order(self) -> None:
        """All offenders are collected at once, so one response can name them all."""
        assert get_missing_risk_assessment_fields({}) == list(REQUIRED_RISK_ASSESSMENT_FIELDS)

    def test_several_missing_fields_are_all_reported(self) -> None:
        """A partially filled payload names every field it is still missing."""
        payload = _complete_risk_assessment()
        payload['risk_owner_id'] = None
        payload.pop('risk_assessment_date')

        assert get_missing_risk_assessment_fields(payload) == ['risk_owner_id', 'risk_assessment_date']


class TestGuardRequiredRiskAssessmentFields:
    """The 400 the write paths raise."""

    def test_a_complete_payload_passes(self) -> None:
        """A complete assessment is not refused."""
        guard_required_risk_assessment_fields(_complete_risk_assessment())  # must not raise

    def test_a_missing_field_aborts_400_naming_it(self) -> None:
        """The response names the offending field."""
        payload = _complete_risk_assessment()
        payload['risk_owner_id'] = None

        with pytest.raises(HTTPException) as err:
            guard_required_risk_assessment_fields(payload)

        assert err.value.code == 400
        assert 'risk_owner_id' in err.value.description

    def test_the_message_names_every_missing_field(self) -> None:
        """All missing fields appear in one message, so the caller can highlight them together."""
        with pytest.raises(HTTPException) as err:
            guard_required_risk_assessment_fields({})

        for field_name in REQUIRED_RISK_ASSESSMENT_FIELDS:
            assert field_name in err.value.description


class TestManagerErrorTemplates:
    """The shape every IsmsManagerErrorMessage keeps, so one rule reads the same on every route."""

    @pytest.mark.parametrize('template', list(IsmsManagerErrorMessage), ids=lambda t: t.name)
    def test_every_template_names_its_entity(self, template: IsmsManagerErrorMessage) -> None:
        """A message that does not say which entity failed would read the same on twelve routes."""
        assert any(placeholder in template.value for placeholder in ENTITY_PLACEHOLDERS)

    @pytest.mark.parametrize('template', list(IsmsManagerErrorMessage), ids=lambda t: t.name)
    def test_exactly_the_single_item_templates_carry_the_id(self, template: IsmsManagerErrorMessage) -> None:
        """The id is in every message about one stored item, and in no message about several."""
        assert (PUBLIC_ID_PLACEHOLDER in template.value) == (template in ID_TEMPLATES)

    @pytest.mark.parametrize('template', list(IsmsManagerErrorMessage), ids=lambda t: t.name)
    def test_every_failure_uses_the_one_verb_form(self, template: IsmsManagerErrorMessage) -> None:
        """"Failed to ..." everywhere - the drift between "Could not" and "Failed to" is what this pins."""
        assert template.value.startswith(FAILURE_PREFIX) == (template not in REFUSALS)

    def test_no_two_entities_share_a_label(self) -> None:
        """A label copied from a sibling entity would name the wrong thing in every message."""
        singulars = [label.singular for label in ALL_LABELS]
        plurals = [label.plural for label in ALL_LABELS]

        assert len(set(singulars)) == len(singulars)
        assert len(set(plurals)) == len(plurals)


class TestManagerErrorMessage:
    """Filling a template with an entity's labels, the id left for the route."""

    def test_the_singular_label_is_filled_and_the_id_kept(self) -> None:
        """``{public_id}`` survives, for handle_manager_errors to fill from the route argument."""
        message = manager_error_message(THREAT_LABEL, IsmsManagerErrorMessage.GET)

        assert THREAT_LABEL.singular in message
        assert PUBLIC_ID_PLACEHOLDER in message
        assert not any(placeholder in message for placeholder in ENTITY_PLACEHOLDERS)

    def test_the_plural_label_is_filled(self) -> None:
        """The list and bulk messages speak of several."""
        message = manager_error_message(VULNERABILITY_LABEL, IsmsManagerErrorMessage.ITERATE)

        assert VULNERABILITY_LABEL.plural in message
        assert not any(placeholder in message for placeholder in ENTITY_PLACEHOLDERS)

    def test_the_result_still_formats_with_the_id(self) -> None:
        """What the decorator does with it next."""
        message = manager_error_message(THREAT_LABEL, IsmsManagerErrorMessage.DELETE)

        assert str(ID_A) in message.format(public_id=ID_A)


class TestManagerErrorMessages:
    """A route's whole table, one template per error class."""

    def test_each_class_gets_its_own_filled_template(self) -> None:
        """Order and pairing are kept - a swapped pair would give each class the other's message."""
        table = manager_error_messages(THREAT_LABEL, {
            _FirstError: IsmsManagerErrorMessage.INSERT,
            _SecondError: IsmsManagerErrorMessage.GET_CREATED,
        })

        assert table == {
            _FirstError: manager_error_message(THREAT_LABEL, IsmsManagerErrorMessage.INSERT),
            _SecondError: manager_error_message(THREAT_LABEL, IsmsManagerErrorMessage.GET_CREATED),
        }

    def test_an_empty_table_stays_empty(self) -> None:
        """Nothing is invented; handle_manager_errors refuses an empty table itself."""
        assert not manager_error_messages(THREAT_LABEL, {})


class TestRequireCreatedItem:
    """The read-back of a created item: found is the answer, missing is the server's own fault."""

    def test_a_found_item_is_answered(self) -> None:
        """The document itself, untouched."""
        item = {'public_id': ID_A}

        assert require_created_item(item, THREAT_LABEL) is item

    @pytest.mark.parametrize('missing', [None, {}], ids=['none', 'empty'])
    def test_a_missing_item_is_a_500(self, missing: dict | None) -> None:
        """Not a 404: the caller asked for nothing, the server lost sight of its own write."""
        with pytest.raises(HTTPException) as exc_info:
            require_created_item(missing, THREAT_LABEL)

        assert exc_info.value.code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert exc_info.value.description == manager_error_message(
            THREAT_LABEL, IsmsManagerErrorMessage.GET_CREATED,
        )


class TestAbortOnUnknownControlMeasures:
    """abort_on_unknown_control_measures - the existence read four routes share"""

    def test_every_measure_stored_passes(self) -> None:
        """The manager reports none missing"""
        manager = MagicMock()
        manager.get_missing_control_measure_ids.return_value = set()

        abort_on_unknown_control_measures(manager, [{'control_measure_id': ID_A}])

        manager.get_missing_control_measure_ids.assert_called_once_with([{'control_measure_id': ID_A}])

    def test_missing_measures_are_a_400_naming_them_sorted(self) -> None:
        """Every unknown id, in order"""
        manager = MagicMock()
        manager.get_missing_control_measure_ids.return_value = {ID_C, ID_A}

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_control_measures(manager, [])

        assert exc_info.value.code == HTTPStatus.BAD_REQUEST
        assert exc_info.value.description == UNKNOWN_CONTROL_MEASURES_MSG.format(unknown=[ID_A, ID_C])

    def test_a_failed_read_is_its_own_500(self) -> None:
        """The base read error - no route table could map it without misnaming another step"""
        manager = MagicMock()
        manager.get_missing_control_measure_ids.side_effect = BaseManagerGetError('down')

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_control_measures(manager, [{'control_measure_id': ID_A}])

        assert (exc_info.value.code, exc_info.value.description) == (
            HTTPStatus.INTERNAL_SERVER_ERROR, CONTROL_MEASURE_LOOKUP_FAILED_MSG,
        )

    def test_any_other_error_propagates(self) -> None:
        """A bug is the route's 500, not this read's 400"""
        manager = MagicMock()
        manager.get_missing_control_measure_ids.side_effect = KeyError('bug')

        with pytest.raises(KeyError):
            abort_on_unknown_control_measures(manager, [])


class TestReadAssessmentAssignments:
    """read_assessment_assignments - one RiskAssessment's stored assignments, the caller's 400 on a failed read"""

    def test_the_assignments_of_the_assessment(self) -> None:
        """Read from the assignment collection by the RiskAssessment's id, answered as read"""
        stored: list[dict[str, Any]] = [{'public_id': ASSIGNMENT_ID, 'risk_assessment_id': ASSESSMENT_ID}]
        manager = MagicMock()
        manager.get_many_from_other_collection.return_value = stored

        assert read_assessment_assignments(manager, ASSESSMENT_ID, CALLER_MESSAGE) == stored
        manager.get_many_from_other_collection.assert_called_once_with(
            IsmsControlMeasureAssignment.COLLECTION, criteria={'risk_assessment_id': ASSESSMENT_ID},
        )

    def test_a_failed_read_answers_the_callers_message(self) -> None:
        """The duplicate and the update read the same way, each naming its own step"""
        manager = MagicMock()
        manager.get_many_from_other_collection.side_effect = BaseManagerGetError('down')

        with pytest.raises(HTTPException) as exc_info:
            read_assessment_assignments(manager, ASSESSMENT_ID, CALLER_MESSAGE)

        assert (exc_info.value.code, exc_info.value.description) == (HTTPStatus.INTERNAL_SERVER_ERROR, CALLER_MESSAGE)

    def test_any_other_error_propagates(self) -> None:
        """A bug is the route's 500"""
        manager = MagicMock()
        manager.get_many_from_other_collection.side_effect = TypeError('bug')

        with pytest.raises(TypeError):
            read_assessment_assignments(manager, ASSESSMENT_ID, CALLER_MESSAGE)


class TestAbortOnUnknownRisks:
    """abort_on_unknown_risks"""

    def test_every_risk_stored_passes(self) -> None:
        """The manager reports none missing"""
        manager = MagicMock()
        manager.get_missing_risk_ids.return_value = set()

        abort_on_unknown_risks(manager, {5})

        manager.get_missing_risk_ids.assert_called_once_with({5})

    def test_missing_risks_are_a_400_naming_them_sorted(self) -> None:
        """Every unknown id, in order"""
        manager = MagicMock()
        manager.get_missing_risk_ids.return_value = {9, 3}

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_risks(manager, {3, 5, 9})

        assert exc_info.value.code == HTTPStatus.BAD_REQUEST
        assert exc_info.value.description == UNKNOWN_RISKS_MSG.format(unknown=[3, 9])


STATE_ID: int = 31
MISSING_STATE_ID: int = 39


@pytest.fixture(name='options_manager')
def fixture_options_manager(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The ExtendableOptionsManager the provider hands out, reporting nothing missing; the requests recorded"""
    manager = MagicMock()
    manager.get_missing_option_ids.return_value = set()
    manager.requested = []

    def _get_manager(manager_type: ManagerType, _user: Any) -> MagicMock:
        manager.requested.append(manager_type)
        return manager

    monkeypatch.setattr(isms_routes_helper.ManagerProvider, 'get_manager', _get_manager)

    return manager


class TestAbortOnUnknownImplementationStates:
    """abort_on_unknown_implementation_states"""

    def test_every_state_stored_passes_with_one_read(self, options_manager: MagicMock) -> None:
        """The IMPLEMENTATION_STATE list, every named id at once"""
        abort_on_unknown_implementation_states([STATE_ID, None, MISSING_STATE_ID, STATE_ID], MagicMock())

        options_manager.get_missing_option_ids.assert_called_once_with(
            OptionType.IMPLEMENTATION_STATE.value, {STATE_ID, MISSING_STATE_ID},
        )
        assert options_manager.requested == [ManagerType.EXTENDABLE_OPTIONS]

    @pytest.mark.parametrize('state_ids', [[], [None, None]], ids=['none', 'null-only'])
    def test_nothing_named_reads_nothing(self, options_manager: MagicMock, state_ids: list[Any]) -> None:
        """null is no state chosen"""
        abort_on_unknown_implementation_states(state_ids, MagicMock())

        options_manager.get_missing_option_ids.assert_not_called()
        assert not options_manager.requested

    def test_unknown_states_are_a_400_naming_them_sorted(self, options_manager: MagicMock) -> None:
        """Missing and of another list alike"""
        options_manager.get_missing_option_ids.return_value = {MISSING_STATE_ID, STATE_ID}

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_implementation_states([MISSING_STATE_ID, STATE_ID], MagicMock())

        assert exc_info.value.code == HTTPStatus.BAD_REQUEST
        assert exc_info.value.description == UNKNOWN_IMPLEMENTATION_STATES_MSG.format(
            unknown=[STATE_ID, MISSING_STATE_ID],
        )

    def test_a_failed_read_is_its_own_500(self, options_manager: MagicMock) -> None:
        """Answered here, not in a route's error table"""
        options_manager.get_missing_option_ids.side_effect = ExtendableOptionsManagerGetError('down')

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_implementation_states([STATE_ID], MagicMock())

        assert (exc_info.value.code, exc_info.value.description) == (
            HTTPStatus.INTERNAL_SERVER_ERROR, IMPLEMENTATION_STATE_LOOKUP_FAILED_MSG,
        )

    def test_a_bug_propagates(self, options_manager: MagicMock) -> None:
        """A programming error is the route's 500"""
        options_manager.get_missing_option_ids.side_effect = TypeError('bug')

        with pytest.raises(TypeError):
            abort_on_unknown_implementation_states([STATE_ID], MagicMock())


OBJECT: str = ObjectReferenceType.OBJECT.value
OBJECT_GROUP: str = ObjectReferenceType.OBJECT_GROUP.value
ASSESSED_ID: int = 51
MISSING_ASSESSED_ID: int = 59
READER_FILTER: dict[str, Any] = {'$or': [{'type_id': {'$nin': [61]}}, {'public_id': {'$in': [7]}}]}


class TestAssessedObjectChanged:
    """assessed_object_changed - the update judges the assessed object only when it changes"""

    @pytest.mark.parametrize('data, changed', [
        ({'object_id_ref_type': OBJECT, 'object_id': ASSESSED_ID}, False),
        ({'object_id_ref_type': OBJECT, 'object_id': MISSING_ASSESSED_ID}, True),
        ({'object_id_ref_type': OBJECT_GROUP, 'object_id': ASSESSED_ID}, True),
    ], ids=['same', 'other-id', 'other-ref-type'])
    def test_either_key_counts(self, data: dict[str, Any], changed: bool) -> None:
        """The id or the reference type"""
        stored: dict[str, Any] = {'object_id_ref_type': OBJECT, 'object_id': ASSESSED_ID, 'risk_id': 1}

        assert assessed_object_changed(data, stored) is changed


class TestReadableObjectFilter:
    """readable_object_filter - the caller's object filter, read only for an OBJECT"""

    def test_an_object_reads_the_callers_filter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """VIEW is the operation"""
        calls: list[Any] = []
        user = MagicMock()
        monkeypatch.setattr(isms_routes_helper, 'scope_filter',
                            lambda caller, operation: calls.append((caller, operation)) or READER_FILTER)

        assert readable_object_filter(OBJECT, user) == READER_FILTER
        assert calls == [(user, ScopeOperation.VIEW)]

    def test_a_group_reads_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Groups carry no ACL"""
        resolve = MagicMock()
        monkeypatch.setattr(isms_routes_helper, 'scope_filter', resolve)

        assert readable_object_filter(OBJECT_GROUP, MagicMock()) == {}
        resolve.assert_not_called()


@pytest.fixture(name='denied_types')
def fixture_denied_types(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The caller's object filter"""
    resolve = MagicMock(return_value=READER_FILTER)
    monkeypatch.setattr(isms_routes_helper, 'scope_filter', resolve)

    return resolve


class TestAbortOnUnknownAssessedObjects:
    """abort_on_unknown_assessed_objects"""

    def test_a_present_object_passes_with_the_filter_handed_on(self, denied_types: MagicMock) -> None:
        """One read, the hidden objects counting as missing"""
        manager = MagicMock()
        manager.get_missing_assessed_ids.return_value = set()

        abort_on_unknown_assessed_objects(manager, OBJECT, {ASSESSED_ID}, MagicMock())

        manager.get_missing_assessed_ids.assert_called_once_with(
            ObjectReferenceType.OBJECT, {ASSESSED_ID}, READER_FILTER,
        )

    def test_nothing_named_reads_nothing(self, denied_types: MagicMock) -> None:
        """No id, no read"""
        manager = MagicMock()

        abort_on_unknown_assessed_objects(manager, OBJECT, set(), MagicMock())

        manager.get_missing_assessed_ids.assert_not_called()
        denied_types.assert_not_called()

    @pytest.mark.parametrize('reference_type, template', [
        (OBJECT, UNKNOWN_ASSESSED_OBJECTS_MSG), (OBJECT_GROUP, UNKNOWN_ASSESSED_OBJECT_GROUPS_MSG),
    ], ids=['object', 'group'])
    def test_missing_ids_are_a_400_naming_them_sorted(self, denied_types: MagicMock, reference_type: str,
                                                      template: str) -> None:
        """One message per kind; a hidden object reads like a missing one"""
        manager = MagicMock()
        manager.get_missing_assessed_ids.return_value = {MISSING_ASSESSED_ID, ASSESSED_ID}

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_assessed_objects(manager, reference_type, {ASSESSED_ID, MISSING_ASSESSED_ID}, MagicMock())

        assert (exc_info.value.code, exc_info.value.description) == (
            HTTPStatus.BAD_REQUEST, template.format(unknown=[ASSESSED_ID, MISSING_ASSESSED_ID]),
        )

    def test_a_group_hands_on_no_filter(self, denied_types: MagicMock) -> None:
        """No grants read"""
        manager = MagicMock()
        manager.get_missing_assessed_ids.return_value = set()

        abort_on_unknown_assessed_objects(manager, OBJECT_GROUP, {ASSESSED_ID}, MagicMock())

        manager.get_missing_assessed_ids.assert_called_once_with(ObjectReferenceType.OBJECT_GROUP, {ASSESSED_ID}, {})
        denied_types.assert_not_called()

    @pytest.mark.parametrize('failure, status', [
        (BaseManagerGetError('down'), HTTPStatus.INTERNAL_SERVER_ERROR),
        (BaseManagerInitError('no manager'), HTTPStatus.BAD_REQUEST),
    ], ids=['read', 'init'])
    def test_a_failed_type_read_is_its_own_answer(self, monkeypatch: pytest.MonkeyPatch, failure: Exception,
                                                  status: HTTPStatus) -> None:
        """Not the route's error table - a failed read the server's 500, a manager not built the 400"""
        monkeypatch.setattr(isms_routes_helper, 'scope_filter', MagicMock(side_effect=failure))

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_assessed_objects(MagicMock(), OBJECT, {ASSESSED_ID}, MagicMock())

        assert (exc_info.value.code, exc_info.value.description) == (status, ASSESSED_OBJECT_LOOKUP_FAILED_MSG)

    def test_a_failed_object_read_is_its_own_400(self, denied_types: MagicMock) -> None:
        """The same answer"""
        manager = MagicMock()
        manager.get_missing_assessed_ids.side_effect = BaseManagerGetError('down')

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_assessed_objects(manager, OBJECT, {ASSESSED_ID}, MagicMock())

        assert exc_info.value.description == ASSESSED_OBJECT_LOOKUP_FAILED_MSG

    def test_a_bug_propagates(self, denied_types: MagicMock) -> None:
        """A programming error is the route's 500"""
        manager = MagicMock()
        manager.get_missing_assessed_ids.side_effect = TypeError('bug')

        with pytest.raises(TypeError):
            abort_on_unknown_assessed_objects(manager, OBJECT, {ASSESSED_ID}, MagicMock())


class TestAbortOnUnknownOptions:
    """abort_on_unknown_options - one check for every ISMS field holding an option id"""

    def test_the_fields_own_list_is_read(self, options_manager: MagicMock) -> None:
        """The OptionType of the field, every named id at once"""
        abort_on_unknown_options(RISK_CATEGORY_OPTION, [STATE_ID, None], MagicMock())

        options_manager.get_missing_option_ids.assert_called_once_with(OptionType.RISK.value, {STATE_ID})

    def test_an_unknown_option_is_named_with_the_fields_label_and_list(self, options_manager: MagicMock) -> None:
        """The message names the field and the list it draws from"""
        options_manager.get_missing_option_ids.return_value = {MISSING_STATE_ID}

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_options(THREAT_VULNERABILITY_SOURCE_OPTION, [MISSING_STATE_ID], MagicMock())

        assert exc_info.value.description == UNKNOWN_OPTIONS_MSG.format(
            label='source', unknown=[MISSING_STATE_ID], option_type=OptionType.THREAT_VULNERABILITY.value,
        )

    def test_a_failed_read_names_the_field(self, options_manager: MagicMock) -> None:
        """Its own 400"""
        options_manager.get_missing_option_ids.side_effect = ExtendableOptionsManagerGetError('down')

        with pytest.raises(HTTPException) as exc_info:
            abort_on_unknown_options(RISK_CATEGORY_OPTION, [STATE_ID], MagicMock())

        assert exc_info.value.description == OPTION_LOOKUP_FAILED_MSG.format(label=RISK_CATEGORY_OPTION.label)

    def test_null_reads_nothing(self, options_manager: MagicMock) -> None:
        """Nothing chosen"""
        abort_on_unknown_options(RISK_CATEGORY_OPTION, [None], MagicMock())

        options_manager.get_missing_option_ids.assert_not_called()

    def test_the_implementation_state_text_is_unchanged(self) -> None:
        """The generic template spells the state refusal exactly as before"""
        assert UNKNOWN_IMPLEMENTATION_STATES_MSG.format(unknown=[1]) == (
            "Unknown implementation state(s) referenced: [1] - each has to be an option of the "
            "IMPLEMENTATION_STATE list!"
        )
        assert IMPLEMENTATION_STATE_LOOKUP_FAILED_MSG == OPTION_LOOKUP_FAILED_MSG.format(label='implementation state')
