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
Implementation of SearchPipelineBuilder

Turns the search bar's parameters into the aggregation that answers `GET|POST /rest/search/`. The
**stage order is the contract**, because each stage narrows the stream the next one sees:

1. a `$sort` on `public_id`, so the page the facet cuts is stable;
2. `active`, when the caller asked for active objects only;
3. one `$match` per TEXT / REGEX parameter, matching the object's own field values OR the values of
   an object it references (`framework/search/search_reference_match.py`: only reference rows count,
   and only referenced objects the caller may read);
4. the TYPE parameters - collected into one `$or` when they are disjunctive (the default), otherwise
   one `$match` each, which is AND;
5. the CATEGORY parameters, resolved BY ID into the union of their categories' type ids (one query);
6. the PUBLIC_ID parameters;
7. **the access stages last** (`access_engine.scope_match_stages`) - they must be part of the pipeline BEFORE the
   caller appends its `$facet`, or the page and the counts would be taken from unfiltered documents.

`SearcherFramework` appends that `$facet` and runs the result; it also reads the `$regex` values back
out of the pipeline (`get_regex_pipes_values`) to highlight the matching fields of each hit.

**A TEXT parameter is matched as a regular expression, not as literal text.** The Angular search bar
escapes the term before sending it (`search-bar.component.ts`), so the UI behaves literally - but an
API client posting `searchForm: "text"` gets regex semantics: `Data (EU)` does not match itself.
Aligning the two ends fully needs the frontend to stop escaping at the same time (escaping every TEXT
term here would double-escape what it already escaped), so the two ends stay as they are.

**One symptom of that is closed here:** a TEXT term that is not a usable pattern is matched as a
literal instead of being handed to the database to refuse, so `*` and `[unclosed` answer results
rather than a 400. It needs no frontend change, because every term the search bar sends is
escaped and therefore always compiles - the fallback can only fire for a term the UI never produces.
The other two symptoms remain and are the half the two ends have to change together: `C++` and
`Data (EU)` are both **valid** patterns, so nothing here can tell that they were meant literally.
"""
from logging import Logger, getLogger
from typing import Any, TYPE_CHECKING

from cmdb.manager.query_builder.pipeline_builder import PipelineBuilder

from cmdb.models.user_model import CmdbUser
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.framework.search.search_param import SearchParam
from cmdb.framework.search.searchable_values import searchable_value_condition
from cmdb.framework.search.search_constants import (
    SEARCH_REGEX_FLAGS,
    SearchFormType,
    SearchSettingKey,
)
from cmdb.models.category_model.category_constants import CategoryKey
from cmdb.framework.search.search_pattern import as_executable_pattern
from cmdb.framework.search.search_reference_match import build_text_term_stages
from cmdb.models.access_model import AccessControlPermission
from cmdb.manager.access_engine_reach import access_engine

if TYPE_CHECKING:
    # Imported for type checking only - importing at module level would create a circular import
    # (cmdb.manager -> query_builder -> this module -> cmdb.manager), which is why this builder is
    # exported from the query_builder package while resolving its managers lazily inside build()
    from cmdb.manager import CategoriesManager, ObjectsManager
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The pipeline key holding a regex, read back out of a built pipeline to highlight the hits
REGEX_OPERATOR: str = '$regex'

# -------------------------------------------------------------------------------------------------------------------- #
#                                             SearchPipelineBuilder - CLASS                                            #
# -------------------------------------------------------------------------------------------------------------------- #
class SearchPipelineBuilder(PipelineBuilder):
    """
    A query builder for search-specific database aggregation pipelines

    This class constructs a pipeline for performing search queries, allowing dynamic modification
    of pipeline stages

    Inherits from:
        PipelineBuilder: The base class for building aggregation query pipelines
    """

    def __init__(self, pipeline: list[dict[str, Any]] | None = None) -> None:
        """
        Initializes the SearchPipelineBuilder

        Args:
            pipeline (list[dict[str, Any]] | None): An ALREADY BUILT search pipeline to work on - what
                `SearcherFramework` hands in so it can read the search patterns back out and append
                its facet. `build()` does not extend it: it assembles a complete pipeline of its own
                (see that method). Defaults to an empty pipeline
        """
        super().__init__(pipeline=pipeline)


    def get_regex_pipes_values(self) -> list[str]:
        """
        Extracts every `$regex` value the pipeline carries, at any depth

        These are the patterns the search matched with, and the search result highlights each hit's
        fields against them - so a pattern missed here silently costs the highlighting of one search
        parameter. Walks dicts and lists all the way down, because a `$match` may nest its
        expressions under `$or` / `$and` several levels deep. A pattern is answered once even where the
        pipeline carries it twice - a broad term's reference join matches it inside the join and again
        outside - since highlighting a field twice for one pattern shows nothing new

        Returns:
            list[str]: The regex values, in the order the stages first carry them
        """
        values: list[str] = [value for pipe in self.pipeline for value in _extract_values(REGEX_OPERATOR, pipe)]

        return list(dict.fromkeys(values))


    def build(self,
              params: list[SearchParam],
              user: CmdbUser | None = None,
              permission: AccessControlPermission | None = None,
              active_flag: bool = False) -> list[dict[str, Any]]:
        # A search pipeline is inherently branchy (text / type / category / publicID / permission stages)
        # pylint: disable=arguments-differ
        """
        Builds the search aggregation out of the search bar's parameters

        Assembles a COMPLETE pipeline in the documented stage order - any stages this builder was
        constructed with are not part of it. That is why `SearcherFramework`, which is handed a
        pipeline that is already built, never calls this method.

        Args:
            params (list[SearchParam]): The search parameters, as the search bar sent them
            user (CmdbUser | None): The user the search runs for; required for the access stages.
                                    Defaults to None
            permission (AccessControlPermission | None): The permission the access stages check.
                                    Defaults to None
            active_flag (bool): Whether to restrict the search to active objects. Defaults to False

        Returns:
            list[dict[str, Any]]: The aggregation stages, access filtering included when a user and a permission
                were given
        """
        # Imported lazily to avoid a circular import at module load (see the TYPE_CHECKING note above)
        # pylint: disable=import-outside-toplevel
        from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType

        categories_manager: CategoriesManager = ManagerProvider.get_manager(ManagerType.CATEGORIES, user)
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, user)

        # Resolved once: the text stages restrict the referenced objects by it, and the hits are
        # restricted by it last
        acl_stages: list[dict[str, Any]] = access_engine().scope_match_stages(
            user, access_engine().permission_operations(permission)) if user and permission else []

        self.pipeline = [self.sort_(CmdbObjectKey.PUBLIC_ID.value, 1)]

        if active_flag:
            self.add_pipe(self.match_({CmdbObjectKey.ACTIVE.value: {'$eq': True}}))

        self._add_text_stages(params, objects_manager, acl_stages)
        self._add_type_stages(params)
        self._add_category_stages(params, categories_manager)
        self._add_public_id_stages(params)

        # LAST: the access filter has to be in the pipeline before the caller appends its facet
        self.pipeline = [*self.pipeline, *acl_stages]

        return self.pipeline


    def _add_text_stages(
            self,
            params: list[SearchParam],
            objects_manager: 'ObjectsManager',
            acl_stages: list[dict[str, Any]]) -> None:
        """
        Adds the stages of every TEXT or REGEX parameter - one `$match` each, as a rule

        Each parameter keeps the objects whose own field values match it OR that reference a readable
        object whose own values match it (`build_text_term_stages`). Several parameters are AND: one
        may be satisfied by the object itself and another through a reference.

        Both forms are matched as regular expressions - see the module docstring for what that means
        for a client that does not escape a TEXT term. The one difference is that a TEXT term which
        is **not a usable pattern** is matched as a literal rather than handed to
        the database to refuse (`as_executable_pattern`): a search box must not answer 400 because
        somebody typed `*`. A term that *is* a usable pattern is still executed as one.
        A REGEX term is passed through untouched, because there the caller asked
        for a pattern and a stricter engine's opinion of it must not silently change their query.

        The parameters keep the order they were sent in - consecutive `$match` stages commute, but
        the pipeline is read in tests and in logs, and reordering it for no reason makes both harder

        Args:
            params (list[SearchParam]): The search parameters to read the text forms from
            objects_manager (ObjectsManager): Collects the referenced objects each term matches
            acl_stages (list[dict[str, Any]]): The caller's access-control stages; empty for none
        """
        for param in _params_of(params, SearchFormType.TEXT, SearchFormType.REGEX):
            pattern: str = param.search_text

            if param.search_form == SearchFormType.TEXT:
                pattern = as_executable_pattern(pattern)

            value_condition: dict[str, Any] = searchable_value_condition(pattern, SEARCH_REGEX_FLAGS)

            self.pipeline = [
                *self.pipeline, *build_text_term_stages(objects_manager, value_condition, acl_stages),
            ]


    def _add_type_stages(self, params: list[SearchParam]) -> None:
        """
        Adds the TYPE parameters, either as one `$or` or as one `$match` each

        `disjunction` decides which, and it defaults to True: several type tags widen a search rather
        than narrowing it to nothing, which is what the search bar's payload relies on. A parameter
        carrying no type ids contributes no stage at all

        Args:
            params (list[SearchParam]): The search parameters to read the type forms from
        """
        disjunction_query: list[dict[str, Any]] = []

        for param in _params_of(params, SearchFormType.TYPE):
            type_ids = param.settings.get(SearchSettingKey.TYPES.value, [])

            if not type_ids:
                continue

            type_id_in = self.in_(CmdbObjectKey.TYPE_ID.value, type_ids)

            if param.disjunction:
                disjunction_query.append(type_id_in)
            else:
                self.add_pipe(self.match_(type_id_in))

        if disjunction_query:
            self.add_pipe(self.match_(self.or_(disjunction_query)))


    def _add_category_stages(self, params: list[SearchParam], categories_manager: 'CategoriesManager') -> None:
        """
        Adds ONE type-id `$match` over the types of every category the category parameters name

        The categories are the ones each parameter names by public_id under `settings['categories']` - the
        search bar sends the ids of the categories the user picked, and `SearchParam` refuses a CATEGORY parameter
        without them. The parameter's text (the typed term, or the category's label) is a display value and is not
        matched: a label taken as a pattern would also find "Network Storage" for "Network", nothing for "Servers
        (EU)", and fail on "Servers (". All category parameters are resolved in ONE projected query over the union
        of their ids, and the stage asks for the UNION of those categories' types: a CmdbType sits in at most one
        category, so one `$match` per category would AND disjoint sets together and answer nothing. Ids that name
        no category, or only empty categories, match no object

        Args:
            params (list[SearchParam]): The search parameters to read the category forms from
            categories_manager (CategoriesManager): Manager used to resolve the categories' types
        """
        category_ids: list[int] = sorted({
            category_id
            for param in _params_of(params, SearchFormType.CATEGORY)
            for category_id in param.settings[SearchSettingKey.CATEGORIES.value]
        })

        if not category_ids:
            return

        type_ids: list[int] = categories_manager.get_type_ids_of_categories(
            self.in_(CategoryKey.PUBLIC_ID.value, category_ids),
        )

        self.add_pipe(self.match_(self.in_(CmdbObjectKey.TYPE_ID.value, type_ids)))


    def _add_public_id_stages(self, params: list[SearchParam]) -> None:
        """
        Adds a `public_id` `$match` per PUBLIC_ID parameter

        The text is read as an integer, which `SearchParam` guarantees is possible: it refuses a
        PUBLIC_ID parameter whose text is not a whole number

        Args:
            params (list[SearchParam]): The search parameters to read the public_id forms from
        """
        for param in _params_of(params, SearchFormType.PUBLIC_ID):
            self.add_pipe(self.match_({CmdbObjectKey.PUBLIC_ID.value: int(param.search_text)}))


def _params_of(params: list[SearchParam], *forms: SearchFormType) -> list[SearchParam]:
    """
    Filters the search parameters down to the given forms

    Read through `SearchFormType` rather than the form strings: `SearchParam` validates against that
    enum, so a form spelled by hand here could accept a value the parameter class rejects - or miss
    one it accepts

    Args:
        params (list[SearchParam]): Every parameter the request carried
        *forms (SearchFormType): The forms to keep

    Returns:
        list[SearchParam]: The matching parameters, in the order they were sent
    """
    wanted = {form.value for form in forms}

    return [param for param in params if param.search_form in wanted]


def _extract_values(key: str, node: Any) -> list[Any]:
    """
    Collects every value stored under the given key, at any depth of dicts and lists

    Used to read the `$regex` patterns back out of a built pipeline. Recurses through lists as well
    as dicts, and through lists nested in lists - a `$match` nests its expressions under `$or` /
    `$and`, and those are lists of dicts

    Args:
        key (str): The key to collect the values of
        node (Any): The pipeline, a stage, or any value inside one

    Returns:
        list[Any]: The collected values, in document order
    """
    if isinstance(node, dict):
        values: list[Any] = []

        for node_key, node_value in node.items():
            if node_key == key:
                values.append(node_value)

            values.extend(_extract_values(key, node_value))

        return values

    if isinstance(node, list):
        return [value for entry in node for value in _extract_values(key, entry)]

    return []
