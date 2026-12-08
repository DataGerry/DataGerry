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
How one search term finds an object through what it references

A search term matches a CmdbObject when one of the object's **own** field values matches it, or when
the object **references** another object one of whose own field values matches it - a search for a
customer's name finds the servers pointing at that customer. Both `GET|POST /search/` and the quick
search count answer that question through this module, so the two cannot disagree.

**The join is reversed.** Rather than joining every object with everything it references and then
matching the merged fields, the term is matched first, on its own, against the objects that could be
referenced - one plain query, answering their `public_id`s - and a candidate is then kept if its own
values match OR one of its **reference rows** carries one of those ids. No document is joined, so a
hit comes back exactly as stored: nothing is projected away and no referenced value is folded into it.

Four rules the reversal makes explicit:

* **only reference rows count** - a stored row whose `type` is one of `REFERENCE_FIELD_KINDS`. A
  number field whose value happens to equal an object's id is a number; a legacy row without a
  `type` is not counted either
* **only readable referenced objects count** - the first query carries the caller's access stages, so an
  object cannot be found by the contents of an object the caller may not read
* **only an object with a numeric `public_id` can be referenced** - every write path sets one, but the
  unique index lets one damaged document without it (missing or null) into the collection. Such a document
  is never one of the referenced ids, and an unset reference row (a null value) never matches: a null id
  in the list would make every empty reference field a match, and a missing one failed the search
* **the answer does not depend on how many objects the term matches** - past
  `MAX_REFERENCED_MATCH_IDS`, the id list would outgrow what an aggregation command may carry, so the
  same rule is evaluated by a join in the database instead: identical result, at one `public_id` index
  read per candidate. The join is an equality join (`localField` / `foreignField`) on purpose - the same
  match written as `$in` inside `$expr` uses no index and scans the collection once per candidate

A caller may match the candidate's own values and the referenced objects' values with **different
conditions** (`own_condition`): the object list's `?search=` also searches the candidate's `public_id`
and timestamps, but only the field values of what it references. Without one, both sides use the same
condition - what `GET|POST /search/` and the quick search count do
"""
from typing import Any, TYPE_CHECKING

from cmdb.database.database_constants import QUERY_TIME_LIMIT_MS
from cmdb.utils import Builder
from cmdb.models.object_model.cmdb_object import CmdbObject
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectFieldKey, CmdbObjectKey
from cmdb.framework.search.search_constants import (
    MAX_REFERENCED_MATCH_IDS,
    NUMERIC_BSON_TYPE,
    REFERENCE_FIELD_KINDS,
    REFERENCE_VALUES_FIELD,
    REFERENCED_MATCH_FIELD,
)

if TYPE_CHECKING:
    # Imported for type checking only - cmdb.manager imports the query builders, which import this
    # module, so a module-level import would be circular
    from cmdb.manager import ObjectsManager
# -------------------------------------------------------------------------------------------------------------------- #

__all__ = [
    'REFERENCEABLE_OBJECT_CONDITION',
    'build_reference_rows_condition',
    'build_term_join_stages',
    'build_text_term_stages',
    'collect_referenced_match_ids',
]

#: Only an object with a numeric public_id can be referenced - a damaged document without one (missing or null)
#: never takes part in a reference match
REFERENCEABLE_OBJECT_CONDITION: dict[str, Any] = {CmdbObjectKey.PUBLIC_ID.value: {'$type': NUMERIC_BSON_TYPE}}


def collect_referenced_match_ids(
        objects_manager: 'ObjectsManager',
        value_condition: dict[str, Any],
        acl_stages: list[dict[str, Any]],
        limit: int = MAX_REFERENCED_MATCH_IDS,
        time_limit_ms: int = QUERY_TIME_LIMIT_MS) -> list[int] | None:
    """
    Answers the public_ids of the objects whose own field values match a term

    These are the objects a candidate may reference to be found through them. The caller's access
    stages run here, so an object the caller may not read is never one of them; neither is a damaged document without
    a numeric public_id (``REFERENCEABLE_OBJECT_CONDITION``), whose missing id would fail the read and whose null
    id would match every unset reference row.

    The term is the client's and no index serves it, so the query runs under the search's time budget of its own:
    it runs while the search is being built, before the budgeted search itself, and reads up to `limit` + 1 ids

    Args:
        objects_manager (ObjectsManager): Runs the query against `framework.objects`
        value_condition (dict[str, Any]): The term's match on the own field values
        acl_stages (list[dict[str, Any]]): The caller's access-control stages; empty for none
        limit (int): The most ids answered as a list. Defaults to MAX_REFERENCED_MATCH_IDS
        time_limit_ms (int): The server-side time budget, in milliseconds. Defaults to QUERY_TIME_LIMIT_MS

    Raises:
        ObjectsManagerIterationError: If the query failed - wrapping a DocumentQueryTimeLimitError when it ran past
            its time budget, which the search routes answer with the slow-query 503

    Returns:
        list[int] | None: The matching ids, or None when there are more than `limit` of them
    """
    pipeline: list[dict[str, Any]] = [
        Builder.match_(value_condition),
        *acl_stages,
        Builder.match_(REFERENCEABLE_OBJECT_CONDITION),
        Builder.project_({'_id': 0, CmdbObjectKey.PUBLIC_ID.value: 1}),
        # One past the limit is enough to know the limit was passed, without reading the rest
        Builder.limit_(limit + 1),
    ]

    public_ids: list[int] = [
        document[CmdbObjectKey.PUBLIC_ID.value]
        for document in objects_manager.aggregate_objects_within_time_limit(pipeline, time_limit_ms)
    ]

    return None if len(public_ids) > limit else public_ids


def build_reference_rows_condition(referenced_ids: list[int]) -> dict[str, Any]:
    """
    Builds the condition "one of the object's reference rows carries one of these ids"

    Row kind and row value are matched in ONE `$elemMatch`, so both have to hold for the same row: a
    reference row pointing elsewhere next to a number row holding one of the ids does not match

    Args:
        referenced_ids (list[int]): The ids a reference row has to carry

    Returns:
        dict[str, Any]: The query condition on `fields`
    """
    return {
        CmdbObjectKey.FIELDS.value: {
            '$elemMatch': {
                CmdbObjectFieldKey.TYPE.value: {'$in': list(REFERENCE_FIELD_KINDS)},
                CmdbObjectFieldKey.VALUE.value: {'$in': referenced_ids},
            }
        }
    }


def build_term_join_stages(
        value_condition: dict[str, Any],
        acl_stages: list[dict[str, Any]],
        own_condition: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    Evaluates the same rule inside the database, for a term too broad for an id list

    Each candidate's reference values are collected into a working field, and the candidate joins the
    objects whose `public_id` is one of them - an equality join on an array, so each value is one read of
    the unique `public_id` index. Of those, only objects that match the term and pass the caller's access
    rules count; one is enough, so the join stops at the first. Both working fields are removed again, so the
    documents leave the stages as they entered

    Unset reference rows (a null or missing value) are left out of the reference values, and a joined object needs
    a numeric public_id (``REFERENCEABLE_OBJECT_CONDITION``): an equality join matches null to a missing or null
    ``public_id``, so either would join a damaged document without one, and through it every candidate with an
    empty reference field

    Args:
        value_condition (dict[str, Any]): The term's match on a referenced object's own field values
        acl_stages (list[dict[str, Any]]): The caller's access-control stages; empty for none
        own_condition (dict[str, Any] | None): The term's match on the candidate itself; None means
            `value_condition`

    Returns:
        list[dict[str, Any]]: The reference values, the join, the match and the clean-up stage
    """
    candidate_condition: dict[str, Any] = value_condition if own_condition is None else own_condition
    fields_path: str = f'${CmdbObjectKey.FIELDS.value}'
    reference_values: dict[str, Any] = {
        '$map': {
            'input': {
                '$filter': {
                    'input': {'$ifNull': [fields_path, []]},
                    'cond': {
                        '$and': [
                            {'$in': [f'$$this.{CmdbObjectFieldKey.TYPE.value}', list(REFERENCE_FIELD_KINDS)]},
                            # $ifNull first: a missing value is not equal to null in an expression
                            {'$ne': [{'$ifNull': [f'$$this.{CmdbObjectFieldKey.VALUE.value}', None]}, None]},
                        ]
                    },
                }
            },
            'in': f'$$this.{CmdbObjectFieldKey.VALUE.value}',
        }
    }

    return [
        Builder.add_fields_({REFERENCE_VALUES_FIELD: reference_values}),
        Builder.lookup_(
            CmdbObject.COLLECTION,
            REFERENCE_VALUES_FIELD,
            CmdbObjectKey.PUBLIC_ID.value,
            REFERENCED_MATCH_FIELD,
            [
                Builder.match_(value_condition),
                *acl_stages,
                Builder.match_(REFERENCEABLE_OBJECT_CONDITION),
                Builder.limit_(1),
                Builder.project_({'_id': 1}),
            ],
        ),
        Builder.match_(Builder.or_([candidate_condition, {REFERENCED_MATCH_FIELD: {'$ne': []}}])),
        Builder.unset_([REFERENCE_VALUES_FIELD, REFERENCED_MATCH_FIELD]),
    ]


def build_text_term_stages(
        objects_manager: 'ObjectsManager',
        value_condition: dict[str, Any],
        acl_stages: list[dict[str, Any]],
        own_condition: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    Builds the stages keeping only the objects one search term finds, itself or through a reference

    **Runs a query while building** (`collect_referenced_match_ids`), so a caller builds these stages
    inside its own error handling

    Args:
        objects_manager (ObjectsManager): Runs the query collecting the matching referenced objects
        value_condition (dict[str, Any]): The term's match on a referenced object's own field values
        acl_stages (list[dict[str, Any]]): The caller's access-control stages; empty for none
        own_condition (dict[str, Any] | None): The term's match on the candidate itself; None means
            `value_condition`

    Returns:
        list[dict[str, Any]]: One `$match` - or, for a term too broad for an id list, the join stages
            (`build_term_join_stages`)
    """
    candidate_condition: dict[str, Any] = value_condition if own_condition is None else own_condition

    referenced_ids: list[int] | None = collect_referenced_match_ids(
        objects_manager, value_condition, acl_stages, MAX_REFERENCED_MATCH_IDS,
    )

    if referenced_ids is None:
        return build_term_join_stages(value_condition, acl_stages, own_condition)

    if not referenced_ids:
        return [Builder.match_(candidate_condition)]

    return [Builder.match_(Builder.or_([candidate_condition, build_reference_rows_condition(referenced_ids)]))]
