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
Shared constants of the REST API request/response parameters

``ParameterKey`` names the query-string keys the pager is parsed FROM and, for most of them, the keys
of the ``parameters`` block a ``GetMultiResponse`` echoes back - so these strings are **frontend
contract on both sides** and may not be renamed without an Angular change. ``BuilderParamKey`` names
the keys of the ``get_builder_params`` output, which is the internal hand-off to ``BuilderParameters``
and is NOT part of that contract

The defaults and bounds are named here too, because the pager applies them in more than one place
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'ParameterKey',
    'BuilderParamKey',
    'DEFAULT_LIMIT',
    'DEFAULT_SORT',
    'FIRST_PAGE',
    'UNLIMITED_LIMIT',
    'SORT_ASCENDING',
    'SORT_DESCENDING',
    'VALID_SORT_ORDERS',
    'ALLOWED_PIPELINE_STAGES',
    'ALLOWED_LOOKUP_COLLECTIONS',
    'OBJECTS_LOOKUP_TARGET',
    'WRITE_PIPELINE_STAGES',
    'DENIED_EXPRESSION_OPERATORS',
    'ALLOWED_FILTER_OPERATORS',
    'ITERATING_EXPRESSION_OPERATORS',
    'ARRAY_COMBINING_OPERATORS',
    'ARRAY_BUILDING_OPERATORS',
    'MAX_ARRAY_OPERANDS',
    'MAX_ARRAY_BUILDING_OPERATORS',
    'MAX_FILTER_STAGES',
    'MAX_REDUCE_VALUE_READS',
    'REDUCE_OPERATOR',
    'REDUCE_VALUE_VARIABLE',
    'REDUCE_VARIABLES',
    'DEFAULT_MAP_VARIABLE',
    'OPERATOR_PREFIX',
    'VARIABLE_PREFIX',
    'FIELD_PATH_SEPARATOR',
    'LookupKey',
    'IterationKey',
]


class LookupKey(BaseStrEnum):
    """
    Keys of a ``$lookup`` stage that the client-pipeline guard has to read

    FROM names the target collection, which is allow-listed; PIPELINE and LET are the two places a
    ``$lookup`` can nest further client-supplied expressions, so both are walked rather than trusted.
    The type-ACL scoping (``lookup_scope``) puts its ``$match`` at the start of PIPELINE, which MongoDB
    5.0+ also runs for the LOCAL_FIELD / FOREIGN_FIELD form
    """
    FROM = 'from'
    PIPELINE = 'pipeline'
    LET = 'let'
    LOCAL_FIELD = 'localField'
    FOREIGN_FIELD = 'foreignField'


class IterationKey(BaseStrEnum):
    """
    Keys of a ``$map`` / ``$reduce`` body that the client-pipeline guard has to read

    IN is the expression evaluated once per array element - the only part whose cost multiplies, so the
    only part held to the loop rules. AS names a ``$map``'s own variable
    """
    INPUT = 'input'
    AS = 'as'
    IN = 'in'
    INITIAL_VALUE = 'initialValue'


class ParameterKey(BaseStrEnum):
    """
    Query-string keys of the REST pager, and the keys echoed in a GetMultiResponse's `parameters`

    Frontend contract: the Angular services build these query keys and read the echoed block back
    (`api-parameter.ts` / every `*.service.ts` list call), so the string values are fixed
    """
    QUERY_STRING = 'query_string'
    LIMIT = 'limit'
    SORT = 'sort'
    ORDER = 'order'
    PAGE = 'page'
    FILTER = 'filter'
    PROJECTION = 'projection'
    OPTIONAL = 'optional'
    ACTIVE = 'active'
    ACTION = 'action'
    GROUP_ID = 'group_id'
    CATEGORY = 'category'
    UNCATEGORIZED = 'uncategorized'
    # The old name of OPERATIONS - refused by name, so a client still sending it learns the new one
    ACL = 'acl'
    OPERATIONS = 'operations'
    SEARCH = 'search'


class BuilderParamKey(BaseStrEnum):
    """
    Keys of the ``CollectionParameters.get_builder_params`` output

    Internal only - this dict is splatted into ``BuilderParameters(...)``, so the names match that
    constructor rather than the query string. Note ``CRITERIA``: what the wire calls ``filter`` is
    called ``criteria`` from here inward
    """
    CRITERIA = 'criteria'
    LIMIT = 'limit'
    SORT = 'sort'
    ORDER = 'order'
    SKIP = 'skip'


# The shapes a `?projection=` may take: a JSON object of field name -> 1 / 0 (true / false), or a JSON list of field
# names. Anything else is refused as a client error (HTTP 400) when the parameters are parsed, before a response ever
# projects with it - a truthy operator document such as {"$slice": 1} counts as neither flag
PROJECTION_FLAGS: frozenset[int] = frozenset({0, 1})
PROJECTION_SHAPE_MESSAGE: str = (
    "The 'projection' must be a JSON object of field names mapped to 1 or 0, or a JSON list of field names"
)
PROJECTION_KEY_MESSAGE: str = "A 'projection' field name must be a non-empty string - got {key!r}"
PROJECTION_FLAG_MESSAGE: str = "The 'projection' of '{key}' must be 1 or 0 (true or false) - got {flag!r}"

#: Page size applied when the caller sends no `limit`
DEFAULT_LIMIT: int = 10

#: Sort key applied when the caller sends no `sort`
DEFAULT_SORT: str = 'public_id'

#: Lowest page number there is. A caller asking for page 0 or a negative page is asking for the start
#: of the collection, so the pager clamps to this rather than refusing - see CollectionParameters
FIRST_PAGE: int = 1

#: `limit=0` means "no limit" rather than "no results"; BuilderParameters.has_limit keys off it and the
#: frontend relies on it for its unbounded reads
UNLIMITED_LIMIT: int = 0

#: The only two values MongoDB's `$sort` accepts
SORT_ASCENDING: int = 1
SORT_DESCENDING: int = -1
VALID_SORT_ORDERS: frozenset[int] = frozenset({SORT_ASCENDING, SORT_DESCENDING})


# -------------------------------------------------------------------------------------------------------------------- #
#                                        CLIENT AGGREGATION-PIPELINE ALLOW-LISTS                                       #
# -------------------------------------------------------------------------------------------------------------------- #

#: Aggregation stages a client may send in ``?filter=``
#:
#: A list-shaped filter is spliced into the aggregation verbatim, so this list - not MongoDB - decides
#: what a caller can make the database do. It holds **exactly** the stages the Angular frontend builds
#: into a filter today, counted across ``app/src``, and nothing else: widening it is a decision, not a
#: convenience. ``$sort`` / ``$limit`` / ``$skip`` are deliberately absent - the pager appends its own
#: and the frontend never sends them - and so is every stage that reads or writes another collection
#: apart from the one ``$lookup`` target below
#:
#: ``$lookup`` and ``$group`` are here **only because the frontend depends on them** and removing
#: them would break live screens; the call sites have to move server-side first
ALLOWED_PIPELINE_STAGES: frozenset[str] = frozenset({
    '$match',
    '$addFields',
    '$project',
    '$group',
    '$lookup',
})

#: Collections a client-supplied ``$lookup`` may target
#:
#: Only the one the frontend still joins against: objects, for the object search and the reference tables
#: (their server-side replacement is ``?search=`` on ``GET /objects/`` and ``GET /objects/references/<id>``).
#: Without this bound, ``$lookup`` reads ANY collection in the database - ``management.users`` included,
#: which is how a caller could read password digests through any list route.
#:
#: ``framework.categories`` is NOT on it: a join into it handed out whole category documents to a caller
#: without ``CategoryRight.VIEW``, and the category screens ask ``GET /types/?category=<id>`` /
#: ``?uncategorized=true`` instead
#: The one collection a client ``$lookup`` may join - CmdbObject.COLLECTION, spelled out here because the model
#: package cannot be imported into this constants module without closing an import cycle. Every join into it is
#: narrowed to the caller's readable types before the query runs (``lookup_scope``)
OBJECTS_LOOKUP_TARGET: str = 'framework.objects'

ALLOWED_LOOKUP_COLLECTIONS: frozenset[str] = frozenset({
    OBJECTS_LOOKUP_TARGET,
})

#: Stages that WRITE, refused by name so the rejection says why
#:
#: They are already outside ALLOWED_PIPELINE_STAGES. They are named again because until this guard
#: existed they were refused only by accident: the pager appends ``$sort`` / ``$skip`` after the
#: client's stages and ``$out`` / ``$merge`` must be last, so MongoDB rejected them for the wrong
#: reason. An ordering accident is not a guard
WRITE_PIPELINE_STAGES: frozenset[str] = frozenset({
    '$out',
    '$merge',
})

#: Expression operators refused ANYWHERE inside a filter, at any nesting depth
#:
#: These are not stages, they are expressions, so they ride inside a stage that is itself permitted -
#: ``$function`` inside ``$match``/``$expr`` executes server-side JavaScript on a plain filtered read.
#: A stage-name allow-list alone therefore does not close them, which is why the guard walks values
DENIED_EXPRESSION_OPERATORS: frozenset[str] = frozenset({
    '$function',
    '$accumulator',
    '$where',
})

#: Every operator a client filter may name below its stages, at any depth - anything else is refused
#:
#: The JavaScript operators above are refused by a rule of their own; this list bounds the rest. A
#: deny-list could not: MongoDB evaluates an expression inside one document without looking at the
#: query's time budget (``maxTimeMS`` is checked between documents), so ANY operator that can be made
#: to do unbounded work per document is a way past the budget - nested ``$map`` ran 104 s under the
#: 10 s budget on three documents. Two groups:
#:
#: * the query operators, each a constant amount of work per stored value - the frontend's searches
#:   use most of them and an API caller's ordinary filters the rest
#: * the expression operators the Angular frontend builds into its object searches, counted across
#:   ``app/src``: ``$cond``, ``$toString``, ``$dateToString``, the array builders and ``$first`` (the
#:   ``$group`` accumulator)
#:
#: Widening it is a decision, not a convenience - the same rule as the stage list
ALLOWED_FILTER_OPERATORS: frozenset[str] = frozenset({
    # query operators
    '$and', '$or', '$nor', '$not',
    '$eq', '$ne', '$gt', '$gte', '$lt', '$lte', '$in', '$nin',
    '$exists', '$type', '$size', '$all', '$elemMatch',
    '$regex', '$options',
    '$expr',
    # expression operators the frontend builds
    '$cond', '$toString', '$dateToString',
    '$map', '$reduce', '$setUnion', '$concatArrays',
    # the $group accumulator the frontend builds
    '$first',
})

#: Operators that evaluate their ``in`` once per element of an array
#:
#: Nested, they multiply: four ``$map`` deep over a 50-entry ``fields`` array is 50**4 evaluations per
#: document. So one may not sit inside another's ``in``, and an ``in`` may read only the loop's own
#: variables - a field path there (``in: '$fields'``) turns a linear pass into a quadratic one
ITERATING_EXPRESSION_OPERATORS: frozenset[str] = frozenset({'$map', '$reduce'})

#: Operators that join arrays; each may double what it is given, so each takes at most two operands
ARRAY_COMBINING_OPERATORS: frozenset[str] = frozenset({'$concatArrays', '$setUnion'})

#: Operators that produce an array from arrays, counted across the whole filter
ARRAY_BUILDING_OPERATORS: frozenset[str] = ITERATING_EXPRESSION_OPERATORS | ARRAY_COMBINING_OPERATORS

#: Operands an array-combining operator may take - the frontend joins exactly two arrays
MAX_ARRAY_OPERANDS: int = 2

#: Array-building operators one filter may hold, nested ``$lookup`` pipelines included
#:
#: With at most two operands each, a filter can grow a stored array by at most ``2 ** this`` - and
#: without the cap, twenty stages each doubling the last one's array is 50 * 2**20 elements per
#: document. The frontend's object searches use four
MAX_ARRAY_BUILDING_OPERATORS: int = 6

#: Stages one filter may hold, nested ``$lookup`` pipelines included - the frontend's longest is about 20
MAX_FILTER_STAGES: int = 32

#: How often a ``$reduce``'s ``in`` may read the running value
#:
#: Read twice (``$concatArrays: ['$$value', '$$value']``) the value doubles per element: 2**n for an
#: n-entry input
MAX_REDUCE_VALUE_READS: int = 1

#: The iterating operator with a running value
REDUCE_OPERATOR: str = '$reduce'

#: A ``$reduce``'s running value, and every variable its ``in`` reads (the value and the current element)
REDUCE_VALUE_VARIABLE: str = 'value'
REDUCE_VARIABLES: frozenset[str] = frozenset({REDUCE_VALUE_VARIABLE, 'this'})

#: The variable a ``$map`` binds when its body names none under ``as``
DEFAULT_MAP_VARIABLE: str = 'this'

#: What starts an operator key, a field path (one) or a variable reference (two)
OPERATOR_PREFIX: str = '$'
VARIABLE_PREFIX: str = '$$'

#: Separates a variable from the path read below it (``$$this.value``)
FIELD_PATH_SEPARATOR: str = '.'
