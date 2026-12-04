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
Implementation of BaseQueryBuilder
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.models.access_model import AccessControlPermission
from cmdb.manager.access_engine_reach import access_engine
from cmdb.models.user_model import CmdbUser

from cmdb.utils import Builder
from .builder_parameters import BuilderParameters
from .query_builder_constants import SortPipeline
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                               BaseQueryBuilder - CLASS                                               #
# -------------------------------------------------------------------------------------------------------------------- #
class BaseQueryBuilder(Builder):
    """
    A base class for constructing query objects

    This class provides a foundation for building query structures,
    storing them as a list of dictionaries
    """

    def __init__(self) -> None:
        """
        Initializes the BaseQueryBuilder
        """
        self.query: list[dict[str, Any]] = []
        super().__init__()


    def __len__(self) -> int:
        """Get the length of the query"""
        return len(self.query)

# ------------------------------------------------- PUBLIC FUNCTIONS ------------------------------------------------- #

    def build(self,
              builder_params: BuilderParameters,
              user: CmdbUser | None = None,
              permission: AccessControlPermission | None = None) -> list[dict[str, Any]]:
        """
        Converts the parameters from the call to a MongoDB aggregation pipeline

        Sort keys that target a value inside the ``fields`` array (``fields.<name>``)
        are handled by projecting the matching element's value into a temporary
        ``_sort_value`` field and sorting on that. All other sort keys go through the
        plain ``$sort`` stage.

        The access-control stages come FIRST - before the criteria, the sort and the page. Before the criteria, as
        ``BuilderParameters.add_criteria`` places a server rule: a criteria pipeline's own stages (a ``$project``
        dropping ``type_id``, an ``$addFields`` rewriting it) never decide what the rule sees. Before the sort and
        the page, so the skipped and limited documents are the ones the user may access - skipping first would skip
        documents out of the unfiltered set, and a page could silently omit rows the user is allowed to see.

        A `projection` on the parameters is the LAST stage: the page is chosen from whole documents, sorted by any
        key, and only what it returns is trimmed - the separate count never sees it.

        Returns:
            list[dict[str, Any]]: The build query
        """
        access_stages: list[dict[str, Any]] = access_engine().scope_match_stages(
            user, access_engine().permission_operations(permission)) if user and permission else []
        self.query = [*access_stages, *self.__init_query(builder_params.get_criteria())]

        self._append_sort_stage(builder_params.get_sort(), builder_params.get_order())

        self.query.append(self.skip_(builder_params.get_skip()))

        if builder_params.has_limit():
            self.query.append(self.limit_(builder_params.get_limit()))

        if builder_params.projection:
            self.query.append(self.project_(builder_params.projection))

        return self.query


    def count(self, criteria: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Count the number of documents - an access rule is part of the criteria (``BaseManager``
        ``_apply_acl_to_builder_params``), so the count and the rows it belongs to are filtered alike

        Args:
            criteria (dict[str, Any] | list[dict[str, Any]]): Filter for documents

        Returns:
            list[dict[str, Any]]: Query with count stages
        """
        self.query = self.__init_query(criteria)
        self.query.append(self.count_('total'))

        return self.query

# ------------------------------------------------- HELPER - SECTION ------------------------------------------------- #

    def clear(self) -> None:
        """
        Resets the query to an empty stage list, the state the constructor starts from

        The attribute stays a list, so `len(builder)` and appending a stage keep working after a clear
        """
        self.query = []


    def _append_sort_stage(self, sort_key: str, sort_order: int) -> None:
        """
        Appends the sort stage(s) to ``self.query``

        For keys starting with ``fields.``, the matching element of the ``fields`` array
        is extracted, converted to a lowercased string, and stored in a temporary
        ``_sort_value`` field which is then sorted on (and finally projected away).
        ``public_id`` is used as a stable tiebreaker so pagination remains deterministic
        when two rows share the same sort value

        All other sort keys produce a plain ``$sort`` stage on the given path, ending on ``public_id`` in the
        same direction unless the key already is ``public_id``. Without it, documents sharing a value (logs of
        one bulk edit share a ``log_time`` millisecond) come back in no fixed order, so the same document can
        appear on two pages and another on none. The same direction is what lets an index ending on
        ``(<key>, public_id)`` serve the sort read forwards or backwards

        Args:
            sort_key (str): The sort key (e.g. ``"public_id"`` or ``"fields.text-19742"``)
            sort_order (int): ``1`` for ascending, ``-1`` for descending
        """
        if sort_key and sort_key.startswith(SortPipeline.FIELDS_PREFIX):
            field_name = sort_key[len(SortPipeline.FIELDS_PREFIX):]

            self.query.append(self.add_fields_({
                SortPipeline.TEMP_KEY: {
                    '$toLower': {
                        '$convert': {
                            'input': {
                                '$first': {
                                    '$map': {
                                        'input': {
                                            '$filter': {
                                                'input': '$fields',
                                                'as': 'f',
                                                'cond': {'$eq': ['$$f.name', field_name]},
                                            }
                                        },
                                        'as': 'f',
                                        'in': '$$f.value',
                                    }
                                }
                            },
                            'to': 'string',
                            'onError': '',
                            'onNull': '',
                        }
                    }
                }
            }))
            self.query.append(self.sort_({SortPipeline.TEMP_KEY: sort_order, SortPipeline.TIE_BREAK_KEY: 1}))
            self.query.append(self.project_({SortPipeline.TEMP_KEY: 0}))
            return

        if sort_key == SortPipeline.TIE_BREAK_KEY:
            self.query.append(self.sort_(sort_key, sort_order))
            return

        self.query.append(self.sort_({sort_key: sort_order, SortPipeline.TIE_BREAK_KEY: sort_order}))


    def __init_query(self, criteria: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Initialises the query with valid format

        Builds a fresh list and leaves `self.query` untouched; `build` and `count` assign the result

        Args:
            criteria (dict[str, Any] | list[dict[str, Any]]): Filter which should be applied

        Returns:
            list[dict[str, Any]]: The initialised query
        """
        query: list[dict[str, Any]] = []

        if isinstance(criteria, dict):
            query.append(self.match_(criteria))

        elif isinstance(criteria, list):
            for pipe in criteria:
                query.append(pipe)

        return query
