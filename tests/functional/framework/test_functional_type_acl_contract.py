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
Functional tests: a CmdbType carries no ``acl`` - access is managed through the access rules

``POST /types/`` and ``PUT /types/<id>`` refuse any ``acl`` - malformed, the old default in any spelling, an activated
block - with a 400 naming Access & Data Rules, and write nothing; without one they succeed and store none. No Type
answer carries an ``acl`` (no stored Type carries one either - ``updater_20261201`` removed them). The type import
drops an uploaded ``acl``: nothing of it is stored, and the report counts the imported entries that carried an
activated one (``access_not_imported``)
"""
import json
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.type_model import LEGACY_ACL_KEY, CmdbType
from cmdb.interface.rest_api.routes.importer_routes.importer_type_constants import ACCESS_NOT_IMPORTED_NOTE
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import (
    TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE,
)
from tests.functional.framework.test_functional_types_route import _type_payload
from tests.utils.ipam_doc_builders import make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

TYPES_URL: str = '/types/'
IMPORT_CREATE_URL: str = '/import/type/create/'
IMPORT_UPDATE_URL: str = '/import/type/update/'
STORED_TYPE_ID: int = 97601
CREATED_TYPE_NAME: str = 'acl-contract-created'
STORED_TYPE_NAME: str = 'acl-contract-stored'
IMPORTED_BAD_NAME: str = 'acl-contract-imported-bad'
IMPORTED_GOOD_NAME: str = 'acl-contract-imported-good'
ALL_TYPE_NAMES: list[str] = [CREATED_TYPE_NAME, STORED_TYPE_NAME, IMPORTED_BAD_NAME, IMPORTED_GOOD_NAME]
ACL_KEY: str = LEGACY_ACL_KEY
EDITED_LABEL: str = 'Edited'
IMPORTED_LABEL: str = 'Imported'
DEFAULT_ACL: dict[str, Any] = {'activated': False, 'groups': {'includes': {}}}
ACTIVATED_ACL: dict[str, Any] = {'activated': True, 'groups': {'includes': {'2': ['READ', 'UPDATE']}}}
SENT_ACLS: list[Any] = [
    pytest.param(DEFAULT_ACL, id='the-old-default'),
    pytest.param({'activated': False}, id='flag-only'),
    pytest.param(ACTIVATED_ACL, id='activated'),
    pytest.param({'activated': True, 'groups': 42}, id='malformed'),
    pytest.param(None, id='null'),
    pytest.param({}, id='empty'),
]


@pytest.fixture(name='types', autouse=True)
def fixture_types(database_manager: MongoDatabaseManager, database_name: str):
    """The types collection, purged of what these tests write before and after each test"""
    collection = database_manager.get_collection(CmdbType.COLLECTION, database_name)

    def _purge() -> None:
        collection.delete_many({'$or': [{'public_id': STORED_TYPE_ID}, {'name': {'$in': ALL_TYPE_NAMES}}]})

    _purge()
    yield collection
    _purge()


def _create_body(acl: Any) -> dict[str, Any]:
    """A complete create body carrying the given acl"""
    body = _type_payload(STORED_TYPE_ID, 'ACL contract')
    body['name'] = CREATED_TYPE_NAME
    body[ACL_KEY] = acl

    return body


def _store_type(types: Any) -> dict[str, Any]:
    """Stores a type bypassing the routes, and answers its body"""
    body = _type_payload(STORED_TYPE_ID, 'ACL contract')
    body['name'] = STORED_TYPE_NAME
    types.insert_one(dict(body))

    return body


class TestCreate:
    """POST /types/ refuses any acl"""

    @pytest.mark.parametrize('acl', SENT_ACLS)
    def test_any_acl_is_refused(self, rest_api, types, acl: Any) -> None:
        """400 naming Access & Data Rules, no type stored"""
        response = rest_api.post(TYPES_URL, json=_create_body(acl))

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE
        assert types.count_documents({'name': CREATED_TYPE_NAME}) == 0

    def test_without_an_acl_the_type_is_created_without_one(self, rest_api, types) -> None:
        """Nothing stored under the key, nothing answered"""
        body = _create_body(None)
        body.pop(ACL_KEY)

        response = rest_api.post(TYPES_URL, json=body)

        assert response.status_code == HTTPStatus.CREATED
        assert ACL_KEY not in types.find_one({'name': CREATED_TYPE_NAME})
        assert ACL_KEY not in response.get_json()['raw']


class TestUpdate:
    """PUT /types/<id> refuses any acl"""

    @pytest.mark.parametrize('acl', SENT_ACLS)
    def test_any_acl_is_refused_and_nothing_written(self, rest_api, types, acl: Any) -> None:
        """400 naming Access & Data Rules"""
        body = _store_type(types)

        response = rest_api.put(f'{TYPES_URL}{STORED_TYPE_ID}', json={**body, ACL_KEY: acl, 'label': EDITED_LABEL})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE
        assert types.find_one({'public_id': STORED_TYPE_ID})['label'] != EDITED_LABEL

    def test_without_an_acl_the_update_goes_through(self, rest_api, types) -> None:
        """The Type as answered - which carries no acl - goes back and is written"""
        _store_type(types)
        answered: dict[str, Any] = rest_api.get(f'{TYPES_URL}{STORED_TYPE_ID}').get_json()['result']
        sent: dict[str, Any] = {key: value for key, value in answered.items() if key != 'allowed_operations'}

        response = rest_api.put(f'{TYPES_URL}{STORED_TYPE_ID}', json={**sent, 'label': EDITED_LABEL})

        assert ACL_KEY not in answered
        assert response.status_code == HTTPStatus.ACCEPTED
        assert types.find_one({'public_id': STORED_TYPE_ID})['label'] == EDITED_LABEL


class TestRead:
    """No Type answer carries an acl"""

    def test_the_listing_and_the_single_read_answer_none(self, rest_api, types) -> None:
        """Neither the listing nor the single read"""
        body = _store_type(types)

        listing = rest_api.get(f'{TYPES_URL}?filter={json.dumps({"public_id": body["public_id"]})}')
        single = rest_api.get(f'{TYPES_URL}{STORED_TYPE_ID}')

        assert (listing.status_code, single.status_code) == (HTTPStatus.OK, HTTPStatus.OK)
        assert ACL_KEY not in listing.get_json()['results'][0]
        assert ACL_KEY not in single.get_json()['result']


class TestImport:
    """The type import drops an uploaded acl, and reports the activated ones"""

    @staticmethod
    def _upload(rest_api, url: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
        """The import's answer"""
        response = rest_api.post(url, data={'uploadFile': json.dumps(entries, default=str)},
                                 content_type='multipart/form-data')

        assert response.status_code == HTTPStatus.OK

        return response.get_json()

    def test_a_create_stores_no_acl_whatever_the_upload_carried(self, rest_api, types) -> None:
        """Even a malformed block is not judged; the activated one is counted and named in the summary"""
        bad = make_type_doc(0, IMPORTED_BAD_NAME)
        bad.pop('public_id')
        bad[ACL_KEY] = {'activated': True, 'groups': {'includes': {'1': 'READ,UPDATE'}}}
        good = make_type_doc(0, IMPORTED_GOOD_NAME)
        good.pop('public_id')
        good[ACL_KEY] = DEFAULT_ACL

        answer = self._upload(rest_api, IMPORT_CREATE_URL, [bad, good])

        assert (answer['success_imports'], answer['failed_imports'], answer['access_not_imported']) == (2, [], 1)
        assert ACCESS_NOT_IMPORTED_NOTE.format(count=1) in answer['message']
        assert all(ACL_KEY not in document for document in types.find({'name': {'$in': ALL_TYPE_NAMES}}))

    def test_an_update_writes_no_acl(self, rest_api, types) -> None:
        """The uploaded activated acl is counted, not written"""
        body = _store_type(types)

        answer = self._upload(rest_api, IMPORT_UPDATE_URL, [{**body, ACL_KEY: ACTIVATED_ACL, 'label': IMPORTED_LABEL}])

        assert (answer['success_imports'], answer['access_not_imported']) == (1, 1)
        stored: dict[str, Any] = types.find_one({'public_id': STORED_TYPE_ID})
        assert (stored['label'], ACL_KEY in stored) == (IMPORTED_LABEL, False)

    def test_nothing_activated_reports_nothing(self, rest_api, types) -> None:
        """No note, a zero count"""
        good = make_type_doc(0, IMPORTED_GOOD_NAME)
        good.pop('public_id')

        answer = self._upload(rest_api, IMPORT_CREATE_URL, [good])

        assert answer['access_not_imported'] == 0 and 'Access & Data Rules' not in answer['message']
