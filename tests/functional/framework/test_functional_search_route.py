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
Functional coverage for the /search routes

TestTheCategoryFilter seeds categories whose labels a pattern would confuse ("Network" / "Network Storage",
"Servers (EU)") and pins that a CATEGORY parameter filters by the category ids it names, never by its text, and
that a parameter without ids or with settings of the wrong shape is a 400.

Covers the quick-search counter (result envelope, the empty -> zeroed counts, the
ObjectsManagerIterationError -> 400 / unexpected -> 500 mappings, and - against seeded objects - each
state counted as itself, integer counts, the total equal to the search's and an unusable pattern counted as
literal text) and the search framework
(GET + POST happy paths, the query/body parse errors -> 400, a failing search REPORTED as 400/500
rather than as an empty 204, plus the paging contract: `limit=0` means every match, a negative limit
or skip is refused).

TestGetCarriesTheSamePayloadAsPost and TestRequestParametersAreStrict pin the two rules a client
depends on: a GET search carries the same parameter list POST accepts, and a non-numeric `?limit=` or
an unrecognised `?resolve=` is refused rather than served with the default substituted.

TestMatchedFields drives the whole chain against a seeded type + object: a text search must come
back with the matching field reported under `matches`, in the shape the Angular search result
renders (`<cmdb-render-element>` needs a full field entry).
"""
import json
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.manager.manager_provider_model import ManagerProvider
from cmdb.framework.search.search_constants import (
    SearchFormType,
    SearchGroupKey,
    SearchResultKey,
    SearchResultMapKey,
)
from cmdb.framework.search.searcher_framework import SearcherFramework
from cmdb.models.category_model import CmdbCategory
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.errors.manager.objects_manager import ObjectsManagerIterationError
# -------------------------------------------------------------------------------------------------------------------- #

QUICK_COUNT_URL: str = '/search/quick/count/'
SEARCH_URL: str = '/search/'

#: Stamped per render, so it differs between two otherwise identical answers
RENDER_TIME_KEY: str = 'current_render_time'

#: The payload both methods carry - a JSON array of search parameters
TEXT_PARAM: list[dict[str, str]] = [{'searchText': 'searchable', 'searchForm': SearchFormType.TEXT.value}]

TYPE_ID: int = 47601
TYPE_LABEL: str = 'Search Obj Type'
OBJECT_ID: int = 47611
NAME_FIELD: str = 'dg-search-name'
NAME_LABEL: str = 'Name'
NAME_VALUE: str = 'searchable-host-1'
EMPTY_FIELD: str = 'dg-search-empty'
EMPTY_LABEL: str = 'Empty'
TEXT_FIELD_TYPE: str = 'text'

#: Stringifying values before matching turns an unset field into the text 'None', so a search for
#: this term would return every object carrying an empty field
NONE_SEARCH_TERM: str = 'none'


def _type_doc() -> dict[str, Any]:
    """Builds an active CmdbType with a searchable text field plus one that is left unset."""
    field_names = [NAME_FIELD, EMPTY_FIELD]

    return {
        'public_id': TYPE_ID,
        'name': 'search-obj-type',
        'label': TYPE_LABEL,
        'author_id': 1,
        'creation_time': datetime.now(timezone.utc),
        'active': True,
        'fields': [
            {'type': TEXT_FIELD_TYPE, 'name': NAME_FIELD, 'label': NAME_LABEL},
            {'type': TEXT_FIELD_TYPE, 'name': EMPTY_FIELD, 'label': EMPTY_LABEL},
        ],
        'render_meta': {
            'icon': 'fa-cube',
            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': field_names}],
            'summary': {'fields': [NAME_FIELD]},
        },
        'acl': {'activated': False, 'groups': {'includes': None}},
        'version': '1.0.0',
    }


def _object_doc() -> dict[str, Any]:
    """Builds a CmdbObject of the seeded type: one filled field and one left unset."""
    return {
        'public_id': OBJECT_ID,
        'type_id': TYPE_ID,
        'active': True,
        'author_id': 1,
        'version': '1.0.0',
        'creation_time': datetime.now(timezone.utc),
        'fields': [
            {'type': TEXT_FIELD_TYPE, 'name': NAME_FIELD, 'value': NAME_VALUE},
            {'type': TEXT_FIELD_TYPE, 'name': EMPTY_FIELD, 'value': None},
        ],
    }


def _search_body(search_text: str, search_form: str = TEXT_FIELD_TYPE) -> str:
    """Builds the POST body for one search parameter."""
    return json.dumps([{'searchText': search_text, 'searchForm': search_form}])


def _entry_for_seeded_object(body: dict[str, Any]) -> dict[str, Any] | None:
    """Returns the result entry of the seeded object, or None when it is not in the page."""
    for entry in body[SearchResultKey.RESULTS.value]:
        object_information = entry[SearchResultMapKey.RESULT.value]['object_information']

        if object_information['object_id'] == OBJECT_ID:
            return entry

    return None


def _without_render_times(body: dict[str, Any]) -> dict[str, Any]:
    """
    A search answer with each hit's render timestamp dropped

    `current_render_time` is stamped per render, so two identical searches differ by milliseconds -
    the one key that makes two answers unequal without meaning anything.
    """
    stripped = dict(body)
    stripped[SearchResultKey.RESULTS.value] = [
        {
            **entry,
            SearchResultMapKey.RESULT.value: {
                key: value for key, value in entry[SearchResultMapKey.RESULT.value].items()
                if key != RENDER_TIME_KEY
            },
        }
        for entry in body[SearchResultKey.RESULTS.value]
    ]

    return stripped


def _raiser(exc: Exception):
    """Returns a function that ignores its args and raises the given exception."""
    def _fail(*_args, **_kwargs):
        raise exc
    return _fail


def _query_arg(params: list[dict[str, str]]) -> str:
    """URL-encodes a search parameter list for the ?query= form of the route."""
    return quote(json.dumps(params))


class TestQuickSearchCounter:
    """GET /search/quick/count/ aggregates active / inactive / total counts."""

    def test_returns_counts(self, rest_api) -> None:
        """A quick-search count for a non-matching term returns the zeroed counts envelope."""
        response = rest_api.get(f'{QUICK_COUNT_URL}?searchValue=no-such-value-xyz')

        assert response.status_code == HTTPStatus.OK
        body = response.get_json()
        assert set(body) >= {'active', 'inactive', 'total'}

    def test_returns_aggregated_result_when_present(self, rest_api, monkeypatch) -> None:
        """When the aggregation yields a row, it is returned as the response body."""
        counts = {'active': 3, 'inactive': 1, 'total': 4}

        def _aggregate(_self, pipeline: list[dict], _time_limit_ms: int) -> list[dict[str, Any]]:
            # Building the pipeline already collects the term's referenced objects; only the count
            # pipeline itself - the one ending in the counters' $project - answers the row
            return [counts] if 'total' in pipeline[-1].get('$project', {}) else []

        monkeypatch.setattr(ObjectsManager, 'aggregate_objects_within_time_limit', _aggregate)

        response = rest_api.get(QUICK_COUNT_URL)

        assert response.status_code == HTTPStatus.OK
        assert response.get_json() == counts

    def test_iteration_error_returns_500(self, rest_api, monkeypatch) -> None:
        """An ObjectsManagerIterationError during aggregation surfaces as 500."""
        monkeypatch.setattr(
            ObjectsManager, 'aggregate_objects_within_time_limit', _raiser(ObjectsManagerIterationError('boom')),
        )

        assert rest_api.get(QUICK_COUNT_URL).status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """An unexpected error during aggregation surfaces as 500."""
        monkeypatch.setattr(ObjectsManager, 'aggregate_objects_within_time_limit', _raiser(RuntimeError('boom')))

        assert rest_api.get(QUICK_COUNT_URL).status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestSearchFramework:
    """GET/POST /search/ runs a search and returns the results."""

    def test_get_search_succeeds(self, rest_api) -> None:
        """A GET search with an empty query returns a results payload."""
        response = rest_api.get(f'{SEARCH_URL}?query={{}}')

        assert response.status_code == HTTPStatus.OK

    def test_post_search_succeeds(self, rest_api) -> None:
        """A POST search with a valid param list returns a results payload."""
        body = json.dumps([{'searchText': 'x', 'searchForm': 'text'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.OK

    def test_get_invalid_query_returns_400(self, rest_api) -> None:
        """A GET search whose query is not valid JSON is rejected with 400."""
        assert rest_api.get(f'{SEARCH_URL}?query=not-json').status_code == HTTPStatus.BAD_REQUEST

    def test_post_invalid_body_returns_400(self, rest_api) -> None:
        """A POST search whose body is not valid JSON is rejected with 400."""
        response = rest_api.post(SEARCH_URL, data='not-json', content_type='application/json')

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_search_failure_is_reported_not_answered_as_empty(self, rest_api, monkeypatch) -> None:
        """
        A failing search is a 500, not an empty 204

        An error inside the search block answering 204 with an empty body cannot be told apart
        from "nothing matched" - a broken pipeline, a Mongo timeout and an unusable page size would
        all look like a successful empty search.
        """
        monkeypatch.setattr(SearcherFramework, 'aggregate', _raiser(RuntimeError('boom')))

        response = rest_api.get(f'{SEARCH_URL}?query={{}}')

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_an_aggregation_failure_is_a_500(self, rest_api, monkeypatch) -> None:
        """A failed aggregation MongoDB did not refuse as a malformed query is the server's fault: a 500"""
        monkeypatch.setattr(
            SearcherFramework, 'aggregate', _raiser(ObjectsManagerIterationError('bad pipeline')),
        )

        response = rest_api.get(f'{SEARCH_URL}?query={{}}')

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_limit_zero_returns_every_match(self, rest_api) -> None:
        """
        0 means unlimited here as in every paginated route

        A `$limit: 0` is refused by MongoDB, and the refusal is swallowed as an empty 204 - so
        asking for "all results" would answer with none.
        """
        response = rest_api.get(f'{SEARCH_URL}?query={{}}&limit=0')

        assert response.status_code == HTTPStatus.OK
        body = response.get_json()
        assert len(body[SearchResultKey.RESULTS.value]) == body[SearchResultKey.TOTAL_RESULTS.value]

    @pytest.mark.parametrize('query', ['limit=-1', 'skip=-1'], ids=['limit', 'skip'])
    def test_negative_paging_is_refused(self, rest_api, query: str) -> None:
        """A negative page size or offset is an unusable request, not a weaker 'unlimited'"""
        response = rest_api.get(f'{SEARCH_URL}?query={{}}&{query}')

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """An unexpected error before the search runs surfaces as 500."""
        monkeypatch.setattr(ManagerProvider, 'get_manager', _raiser(RuntimeError('boom')))

        assert rest_api.get(f'{SEARCH_URL}?query={{}}').status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestGetCarriesTheSamePayloadAsPost:
    """
    A GET search carries the SAME parameter array as a POST, in ?query=

    Handing the raw JSON to the pipeline builder without building SearchParam objects makes the
    builder read `.search_form` off plain strings and the route answer 500. A GET test sending
    `?query={}` would not catch it - that is the one payload that works either way, because an empty
    parameter list needs no parameters.
    """

    def test_a_real_parameter_list_is_accepted(self, rest_api) -> None:
        """GET accepts the exact payload POST does."""
        response = rest_api.get(f'{SEARCH_URL}?query={_query_arg(TEXT_PARAM)}')

        assert response.status_code == HTTPStatus.OK

    def test_get_and_post_answer_the_same_body(self, rest_api) -> None:
        """Same parameters, same search - the method is only how the payload travels."""
        from_get = rest_api.get(f'{SEARCH_URL}?query={_query_arg(TEXT_PARAM)}').get_json()
        from_post = rest_api.post(
            SEARCH_URL, data=json.dumps(TEXT_PARAM), content_type='application/json',
        ).get_json()

        assert from_get[SearchResultKey.TOTAL_RESULTS.value] == from_post[SearchResultKey.TOTAL_RESULTS.value]

    def test_an_unusable_parameter_is_refused_on_get_too(self, rest_api) -> None:
        """The validation POST has always had now runs for GET: a bad form is a 400, not a 500."""
        bad = [{'searchText': 'x', 'searchForm': 'not-a-form'}]

        assert rest_api.get(f'{SEARCH_URL}?query={_query_arg(bad)}').status_code == HTTPStatus.BAD_REQUEST

    def test_an_empty_object_query_still_works(self, rest_api) -> None:
        """The historical `?query={}` spelling has to keep answering an unfiltered search."""
        assert rest_api.get(f'{SEARCH_URL}?query={{}}').status_code == HTTPStatus.OK

    def test_no_query_at_all_searches_everything(self, rest_api) -> None:
        """Omitting the parameter is the same as sending an empty list."""
        assert rest_api.get(SEARCH_URL).status_code == HTTPStatus.OK


class TestRequestParametersAreStrict:
    """
    A malformed parameter is refused, never silently replaced by its default

    `request.args.get(name, default, int)` catches the ValueError itself and answers the default, so
    `?limit=abc` would be served as an ordinary search with a substituted page size - while
    `?limit=-1` two lines below is a 400. The route parses the numbers itself.
    """

    @pytest.mark.parametrize('query', ['limit=abc', 'skip=abc', 'limit=1.5'], ids=str)
    def test_a_non_numeric_pager_is_refused(self, rest_api, query: str) -> None:
        """Answering 200 with a different page size than the client asked for is a wrong answer."""
        assert rest_api.get(f'{SEARCH_URL}?{query}').status_code == HTTPStatus.BAD_REQUEST

    @pytest.mark.parametrize('query', ['limit=', 'skip='], ids=str)
    def test_an_empty_pager_value_falls_back_to_the_default(self, rest_api, query: str) -> None:
        """Sending the key with no value is 'not sent', which is not the same as sending garbage."""
        assert rest_api.get(f'{SEARCH_URL}?{query}').status_code == HTTPStatus.OK

    @pytest.mark.parametrize('raw', ['true', 'True', 'false', 'False'], ids=str)
    def test_the_documented_resolve_values_are_accepted(self, rest_api, raw: str) -> None:
        """Both spellings of both values, as str_to_bool defines them."""
        assert rest_api.get(f'{SEARCH_URL}?resolve={raw}').status_code == HTTPStatus.OK

    @pytest.mark.parametrize('raw', ['yes', '1', 'maybe'], ids=str)
    def test_an_unrecognised_resolve_is_refused(self, rest_api, raw: str) -> None:
        """`?resolve=1` silently meant False before; a client asking for resolution got ids back."""
        assert rest_api.get(f'{SEARCH_URL}?resolve={raw}').status_code == HTTPStatus.BAD_REQUEST

    def test_an_unrouted_method_is_refused_by_the_router(self, rest_api) -> None:
        """Only GET and POST are registered, which is why the view needs no method branch of its own."""
        assert rest_api.put(SEARCH_URL).status_code == HTTPStatus.METHOD_NOT_ALLOWED


class TestMatchedFields:
    """POST /search/ reports which fields of each hit matched, against a seeded type + object."""

    @pytest.fixture(autouse=True)
    def _seed(self, database_manager: MongoDatabaseManager, database_name: str):
        """Seeds the searchable type + object, cleaning both up after each test."""
        types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
        objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)

        def _purge() -> None:
            types.delete_many({'public_id': TYPE_ID})
            objects.delete_many({'public_id': OBJECT_ID})

        _purge()
        types.insert_one(_type_doc())
        objects.insert_one(_object_doc())
        yield
        _purge()

    def test_search_finds_the_seeded_object(self, rest_api) -> None:
        """A text search for the object's field value returns that object."""
        response = rest_api.post(SEARCH_URL, data=_search_body(NAME_VALUE), content_type='application/json')

        assert response.status_code == HTTPStatus.OK
        assert _entry_for_seeded_object(response.get_json()) is not None

    def test_response_carries_the_documented_envelope(self, rest_api) -> None:
        """The body exposes exactly the keys the Angular SearchResultList model mirrors."""
        response = rest_api.post(SEARCH_URL, data=_search_body(NAME_VALUE), content_type='application/json')

        assert set(response.get_json()) == {key.value for key in SearchResultKey}

    def test_matching_field_is_reported(self, rest_api) -> None:
        """The field whose value matched is listed under `matches`."""
        response = rest_api.post(SEARCH_URL, data=_search_body(NAME_VALUE), content_type='application/json')
        entry = _entry_for_seeded_object(response.get_json())

        matched_names = [match['name'] for match in entry[SearchResultMapKey.MATCHES.value]]

        assert matched_names == [NAME_FIELD]

    def test_matched_entry_is_a_full_field_dict(self, rest_api) -> None:
        """Each match keeps the label/type/value the frontend renders it with."""
        response = rest_api.post(SEARCH_URL, data=_search_body(NAME_VALUE), content_type='application/json')
        entry = _entry_for_seeded_object(response.get_json())

        match = entry[SearchResultMapKey.MATCHES.value][0]

        assert (match['label'], match['type'], match['value']) == (NAME_LABEL, TEXT_FIELD_TYPE, NAME_VALUE)

    def test_partial_term_matches(self, rest_api) -> None:
        """A substring of the value is enough - the term becomes a regex, not an equality test."""
        response = rest_api.post(SEARCH_URL, data=_search_body('searchable'), content_type='application/json')

        assert _entry_for_seeded_object(response.get_json()) is not None

    def test_result_carries_the_rendered_object(self, rest_api) -> None:
        """The wrapped result is the serialized RenderResult the frontend reads its labels from."""
        response = rest_api.post(SEARCH_URL, data=_search_body(NAME_VALUE), content_type='application/json')
        entry = _entry_for_seeded_object(response.get_json())

        result = entry[SearchResultMapKey.RESULT.value]

        assert result['type_information']['type_id'] == TYPE_ID
        assert 'summary_line' in result

    def test_the_per_type_group_is_a_ready_made_type_parameter(self, rest_api) -> None:
        """
        The `groups` entries are what the Angular result bar re-submits as a TYPE tag

        It reads `searchLabel` and `total` off each entry, so these keys are a frontend contract - and
        the group branch of the search facet builds them by hand, where nothing else would notice a
        rename.
        """
        body = rest_api.post(
            SEARCH_URL, data=_search_body(NAME_VALUE), content_type='application/json',
        ).get_json()

        group = next(
            entry for entry in body[SearchResultKey.GROUPS.value]
            if entry[SearchGroupKey.SETTINGS.value][SearchGroupKey.TYPES.value] == [TYPE_ID]
        )

        assert group[SearchGroupKey.SEARCH_FORM.value] == SearchFormType.TYPE.value
        assert group[SearchGroupKey.SEARCH_LABEL.value] == TYPE_LABEL
        assert group[SearchGroupKey.SEARCH_TEXT.value] == TYPE_LABEL
        assert group[SearchGroupKey.TOTAL.value] >= 1

    def test_unmatched_term_returns_no_hit(self, rest_api) -> None:
        """A term absent from every field does not return the seeded object."""
        response = rest_api.post(SEARCH_URL, data=_search_body('no-such-value-xyz'), content_type='application/json')

        assert _entry_for_seeded_object(response.get_json()) is None

    def test_empty_field_is_not_reported_as_matching_none(self, rest_api) -> None:
        """Regression: an unset field stringified to 'None' would match a search for it."""
        response = rest_api.post(SEARCH_URL, data=_search_body(NONE_SEARCH_TERM),
                                 content_type='application/json')
        entry = _entry_for_seeded_object(response.get_json())

        matched_names = [] if entry is None else [match['name'] for match in entry[SearchResultMapKey.MATCHES.value]]

        assert EMPTY_FIELD not in matched_names

    def test_the_marker_changes_nothing_about_the_answer(self, rest_api) -> None:
        """
        A search with the marker answers exactly what the same search without it answers

        Accepting a parameter and IGNORING it are two different claims, and only this one is about
        the second. The marker is kept as a documented no-op, so the pair of searches has to stay
        indistinguishable - including the total, which is what a marker quietly turned into a filter
        would move.
        """
        with_marker = json.dumps([
            {'searchText': NAME_VALUE, 'searchForm': SearchFormType.TEXT.value},
            {'searchText': 'or', 'searchForm': SearchFormType.DISJUNCTION.value,
             'searchLabel': 'or', 'disjunction': True},
        ])
        without_marker = json.dumps([
            {'searchText': NAME_VALUE, 'searchForm': SearchFormType.TEXT.value},
        ])

        answered = rest_api.post(SEARCH_URL, data=with_marker, content_type='application/json').get_json()
        baseline = rest_api.post(SEARCH_URL, data=without_marker, content_type='application/json').get_json()

        assert _without_render_times(answered) == _without_render_times(baseline)
        # ...and the seeded object really is in both, so the comparison is not two empty pages
        assert _entry_for_seeded_object(answered) is not None

    def test_the_marker_contributes_no_highlight(self, rest_api) -> None:
        """
        Its own searchText ('or') must not come back as a matched field

        A hit's `matches` are computed by re-running the EXECUTED pipeline's regexes, so a marker
        that ever reached a stage would start highlighting the letters "or" in every result.
        """
        body = json.dumps([
            {'searchText': NAME_VALUE, 'searchForm': SearchFormType.TEXT.value},
            {'searchText': 'or', 'searchForm': SearchFormType.DISJUNCTION.value,
             'searchLabel': 'or', 'disjunction': True},
        ])

        entry = _entry_for_seeded_object(
            rest_api.post(SEARCH_URL, data=body, content_type='application/json').get_json()
        )

        matched_names = [field['name'] for field in entry[SearchResultMapKey.MATCHES.value]]
        assert matched_names == [NAME_FIELD]

class TestAnUnusableSearchParameterIsRefused:
    """
    A search that cannot read one of its parameters answers 400 instead of searching without it

    Logging and skipping the parameter instead would run the request with fewer criteria than the
    caller sent - and a dropped FILTER returns more objects than the filter allows, with a 200.
    """

    def test_a_parameter_without_a_form_is_a_400(self, rest_api) -> None:
        """The message names the position, which is the only way to identify one tag of several."""
        body = json.dumps([{'searchText': 'srv'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'position 0' in response.get_json()['message']

    def test_an_unknown_form_is_a_400(self, rest_api) -> None:
        """A typo'd form would widen the search silently."""
        body = json.dumps([{'searchText': 'srv', 'searchForm': 'not-a-form'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'not-a-form' in response.get_json()['message']

    def test_one_bad_parameter_refuses_the_whole_request(self, rest_api) -> None:
        """
        The valid tags are not searched on their own

        Answering with the results of a partial filter set is exactly the failure this replaced.
        """
        body = json.dumps([
            {'searchText': 'srv', 'searchForm': 'text'},
            {'searchText': 'x', 'searchForm': 'not-a-form'},
        ])

        assert rest_api.post(SEARCH_URL, data=body, content_type='application/json').status_code \
            == HTTPStatus.BAD_REQUEST

    def test_a_non_numeric_public_id_search_is_a_400_naming_the_form(self, rest_api) -> None:
        """
        It is caught here rather than two layers away, in the pipeline builder's bare int()

        The route could only answer a generic 400 there; the form is known here, so the message says
        what was wrong with which parameter.
        """
        body = json.dumps([{'searchText': 'abc', 'searchForm': 'publicID'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'publicID' in response.get_json()['message']

    def test_the_payload_the_frontend_sends_is_still_accepted(self, rest_api) -> None:
        """
        The search bar's OR mode appends a 'disjunction' marker parameter that nothing reads

        It is accepted on purpose: rejecting it would 400 every OR type search the UI performs.
        """
        body = json.dumps([
            {'searchText': 'srv', 'searchForm': 'text'},
            {'searchText': 'or', 'searchForm': 'disjunction', 'searchLabel': 'or', 'disjunction': True},
        ])

        assert rest_api.post(SEARCH_URL, data=body, content_type='application/json').status_code \
            == HTTPStatus.OK
class TestAnUnusableTextTermIsAnswered:
    """
    A search box must not answer 400 because somebody typed a regex metacharacter

    A TEXT term reaches MongoDB as a regular expression, so an unescaped `*` is not a search that
    finds nothing - it is a query the database refuses. Escaping happens here; the Angular search bar
    escapes every term it sends as well, and an escaped term always compiles.
    """

    @pytest.mark.parametrize('term', ['*', '[unclosed', 'a**', '+'], ids=repr)
    def test_an_unusable_text_term_returns_results_not_400(self, rest_api, term: str) -> None:
        """It is matched as the literal text it evidently was."""
        body = json.dumps([{'searchText': term, 'searchForm': 'text'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.OK

    @pytest.mark.parametrize('term', ['C++', 'Data (EU)'], ids=repr)
    def test_a_usable_text_term_still_answers(self, rest_api, term: str) -> None:
        """A term carrying regex metacharacters is still a valid pattern, so it answers rather than 400s."""
        body = json.dumps([{'searchText': term, 'searchForm': 'text'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.OK

    def test_an_unusable_regex_term_is_still_refused(self, rest_api) -> None:
        """
        The REGEX form is not second-guessed

        A caller who asks for a pattern and gives an invalid one is told, rather than quietly served
        a literal match they did not ask for.
        """
        body = json.dumps([{'searchText': '*', 'searchForm': 'regex'}])

        response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

        assert response.status_code == HTTPStatus.BAD_REQUEST


# The quick count's own objects: one term per state, each found only by its own object
QUICK_ACTIVE_ID: int = 47621
QUICK_INACTIVE_ID: int = 47622
QUICK_NO_FLAG_ID: int = 47623
QUICK_IDS: list[int] = [QUICK_ACTIVE_ID, QUICK_INACTIVE_ID, QUICK_NO_FLAG_ID]
QUICK_COMMON_TERM: str = 'qc-state-probe'
QUICK_ACTIVE_TERM: str = f'{QUICK_COMMON_TERM}-on'
QUICK_INACTIVE_TERM: str = f'{QUICK_COMMON_TERM}-off'
QUICK_NO_FLAG_TERM: str = f'{QUICK_COMMON_TERM}-unset'
#: A value carrying the literal character a broken pattern is made of
QUICK_STAR_VALUE: str = f'{QUICK_ACTIVE_TERM}-*'
#: Terms MongoDB cannot compile as a pattern - counted as literal text, like a TEXT term of /search/
UNUSABLE_PATTERNS: list[str] = ['*', '[unclosed']


def _quick_count(rest_api, term: str) -> Any:
    """The quick count for one term"""
    return rest_api.get(QUICK_COUNT_URL, query_string={'searchValue': term})


def _search_total(rest_api, term: str) -> int:
    """The /search/ total for the same term as a TEXT parameter"""
    body = json.dumps([{'searchText': term, 'searchForm': SearchFormType.TEXT.value}])
    response = rest_api.post(SEARCH_URL, data=body, content_type='application/json')

    return response.get_json()[SearchResultKey.TOTAL_RESULTS.value]


class TestTheQuickCountSplitsTheStates:
    """GET /search/quick/count/ against seeded objects in each state"""

    @pytest.fixture(autouse=True)
    def _seed(self, database_manager: MongoDatabaseManager, database_name: str):
        """The searchable type; one active object (its value carries a '*'), one inactive, one without the flag"""
        types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
        objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)

        def _object(public_id: int, value: str) -> dict[str, Any]:
            return {**_object_doc(), 'public_id': public_id,
                    'fields': [{'name': NAME_FIELD, 'value': value}, {'name': EMPTY_FIELD, 'value': None}]}

        def _purge() -> None:
            types.delete_many({'public_id': TYPE_ID})
            objects.delete_many({'public_id': {'$in': QUICK_IDS}})

        _purge()
        types.insert_one(_type_doc())
        objects.insert_one(_object(QUICK_ACTIVE_ID, QUICK_STAR_VALUE))
        objects.insert_one({**_object(QUICK_INACTIVE_ID, QUICK_INACTIVE_TERM), 'active': False})
        no_flag = _object(QUICK_NO_FLAG_ID, QUICK_NO_FLAG_TERM)
        no_flag.pop('active')
        objects.insert_one(no_flag)
        yield
        _purge()

    @pytest.mark.parametrize('term, expected', [
        (QUICK_ACTIVE_TERM, {'active': 1, 'inactive': 0, 'total': 1}),
        (QUICK_INACTIVE_TERM, {'active': 0, 'inactive': 1, 'total': 1}),
        (QUICK_NO_FLAG_TERM, {'active': 0, 'inactive': 1, 'total': 1}),
        (QUICK_COMMON_TERM, {'active': 1, 'inactive': 2, 'total': 3}),
    ], ids=['active-only', 'inactive-only', 'no-flag', 'mixed'])
    def test_each_state_is_counted_as_itself(self, rest_api, term: str, expected: dict[str, int]) -> None:
        """An inactive-only match is inactive, not active; a missing flag is inactive"""
        response = _quick_count(rest_api, term)

        assert response.status_code == HTTPStatus.OK
        assert response.get_json() == expected

    def test_the_counts_are_integers(self, rest_api) -> None:
        """A total of 3, not 3.0"""
        body = _quick_count(rest_api, QUICK_COMMON_TERM).get_json()

        assert all(isinstance(body[key], int) for key in ('active', 'inactive', 'total'))

    def test_the_total_equals_the_search_total(self, rest_api) -> None:
        """Same term, same caller, same objects"""
        assert _quick_count(rest_api, QUICK_COMMON_TERM).get_json()['total'] == _search_total(rest_api,
                                                                                              QUICK_COMMON_TERM)

    @pytest.mark.parametrize('term', UNUSABLE_PATTERNS)
    def test_an_unusable_pattern_is_counted_like_the_search_does(self, rest_api, term: str) -> None:
        """Matched as literal text - a 200 with the search's own total, never a 400"""
        response = _quick_count(rest_api, term)

        assert response.status_code == HTTPStatus.OK
        assert response.get_json()['total'] == _search_total(rest_api, term)

    def test_a_star_finds_the_value_carrying_one(self, rest_api) -> None:
        """'*' as literal text: the seeded value with a star is among the hits, so the count is not empty"""
        assert _quick_count(rest_api, '*').get_json()['active'] >= 1


# Three categories a label pattern would confuse, one type and one object each; the text term finds all three objects
CATEGORY_SEARCH_TERM: str = 'cat-filter-probe'
#: (category id, label, type id, object id)
FILTER_CATEGORIES: list[tuple[int, str, int, int]] = [
    (47631, 'Network', 47641, 47651),
    (47632, 'Network Storage', 47642, 47652),
    (47633, 'Servers (EU)', 47643, 47653),
]
NETWORK, NETWORK_STORAGE, SERVERS_EU = FILTER_CATEGORIES
#: A category id no category carries
UNKNOWN_CATEGORY_ID: int = 47639


def _category_search(rest_api, *category_params: dict[str, Any]) -> Any:
    """POSTs the probe's text term plus the given CATEGORY parameters"""
    params: list[dict[str, Any]] = [
        {'searchText': CATEGORY_SEARCH_TERM, 'searchForm': SearchFormType.TEXT.value}, *category_params,
    ]

    return rest_api.post(f'{SEARCH_URL}?limit=0', data=json.dumps(params), content_type='application/json')


def _category_param(text: str, settings: Any) -> dict[str, Any]:
    """One CATEGORY parameter as the search bar sends it"""
    return {'searchText': text, 'searchForm': SearchFormType.CATEGORY.value, 'settings': settings}


def _hit_type_ids(response: Any) -> list[int]:
    """The type ids of a search's hits, sorted"""
    return sorted(hit[SearchResultMapKey.RESULT.value]['type_information']['type_id']
                  for hit in response.get_json()[SearchResultKey.RESULTS.value])


class TestTheCategoryFilter:
    """POST /search/ with CATEGORY parameters, against seeded categories"""

    @pytest.fixture(autouse=True)
    def _seed(self, database_manager: MongoDatabaseManager, database_name: str):
        """Each category holds one type with one object carrying the text term"""
        categories = database_manager.get_collection(CmdbCategory.COLLECTION, database_name)
        types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
        objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)

        def _purge() -> None:
            categories.delete_many({'public_id': {'$in': [entry[0] for entry in FILTER_CATEGORIES]}})
            types.delete_many({'public_id': {'$in': [entry[2] for entry in FILTER_CATEGORIES]}})
            objects.delete_many({'public_id': {'$in': [entry[3] for entry in FILTER_CATEGORIES]}})

        _purge()
        for category_id, label, type_id, object_id in FILTER_CATEGORIES:
            categories.insert_one({'public_id': category_id, 'name': f'cat-filter-{category_id}', 'label': label,
                                   'types': [type_id], 'parent': None})
            types.insert_one({**_type_doc(), 'public_id': type_id, 'name': f'cat-filter-type-{type_id}'})
            objects.insert_one({**_object_doc(), 'public_id': object_id, 'type_id': type_id,
                                'fields': [{'name': NAME_FIELD, 'value': CATEGORY_SEARCH_TERM},
                                           {'name': EMPTY_FIELD, 'value': None}]})
        yield
        _purge()

    def test_without_a_category_the_term_finds_all_three(self, rest_api) -> None:
        """The baseline the filter narrows"""
        assert _hit_type_ids(_category_search(rest_api)) == [entry[2] for entry in FILTER_CATEGORIES]

    def test_a_picked_category_excludes_one_whose_label_contains_it(self, rest_api) -> None:
        """Network by id is Network only - not Network Storage"""
        response = _category_search(rest_api, _category_param(NETWORK[1], {'categories': [NETWORK[0]]}))

        assert response.status_code == HTTPStatus.OK
        assert _hit_type_ids(response) == [NETWORK[2]]

    @pytest.mark.parametrize('text', [SERVERS_EU[1], 'Servers ('], ids=['full-label', 'unbalanced'])
    def test_a_label_a_pattern_cannot_match_still_finds_its_category(self, rest_api, text: str) -> None:
        """The text is not matched - as a pattern "Servers (EU)" would find nothing and "Servers (" would fail"""
        response = _category_search(rest_api, _category_param(text, {'categories': [SERVERS_EU[0]]}))

        assert response.status_code == HTTPStatus.OK
        assert _hit_type_ids(response) == [SERVERS_EU[2]]

    def test_two_category_parameters_are_their_union(self, rest_api) -> None:
        """A type sits in one category, so the filter asks for the union"""
        response = _category_search(
            rest_api,
            _category_param(NETWORK[1], {'categories': [NETWORK[0]]}),
            _category_param(SERVERS_EU[1], {'categories': [SERVERS_EU[0]]}),
        )

        assert _hit_type_ids(response) == [NETWORK[2], SERVERS_EU[2]]

    def test_one_parameter_may_name_several_categories(self, rest_api) -> None:
        """The search bar sends every category its list matched under one tag"""
        response = _category_search(
            rest_api, _category_param('Network', {'categories': [NETWORK[0], NETWORK_STORAGE[0]]}),
        )

        assert _hit_type_ids(response) == [NETWORK[2], NETWORK_STORAGE[2]]

    def test_ids_naming_no_category_match_no_object(self, rest_api) -> None:
        """Narrowed to nothing, not ignored"""
        response = _category_search(rest_api, _category_param('gone', {'categories': [UNKNOWN_CATEGORY_ID]}))

        assert response.status_code == HTTPStatus.OK
        assert _hit_type_ids(response) == []

    @pytest.mark.parametrize('settings', [None, {}, {'categories': []}], ids=['none', 'empty', 'no-ids'])
    def test_a_category_parameter_without_ids_is_a_400(self, rest_api, settings: Any) -> None:
        """Skipped, it would widen the search to every category"""
        response = _category_search(rest_api, _category_param(NETWORK[1], settings))

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'must name its categories' in response.get_json()['message']

    @pytest.mark.parametrize('form, settings', [
        (SearchFormType.CATEGORY.value, ['x']),
        (SearchFormType.CATEGORY.value, {'categories': str(NETWORK[0])}),
        (SearchFormType.TYPE.value, ['x']),
        (SearchFormType.TYPE.value, {'types': [str(NETWORK[2])]}),
    ], ids=['category-list', 'category-string-ids', 'type-list', 'type-string-ids'])
    def test_settings_of_the_wrong_shape_are_a_400(self, rest_api, form: str, settings: Any) -> None:
        """Refused by the parameter, before the builder reads the settings"""
        response = _category_search(rest_api, {'searchText': 'x', 'searchForm': form, 'settings': settings})

        assert response.status_code == HTTPStatus.BAD_REQUEST

