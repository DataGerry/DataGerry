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
Unit tests for cmdb.manager.system_manager.cached_user_manager.CachedUserManager

DB-free: each method is invoked unbound on a MagicMock-typed ``self`` so the collaborators (self.dbm and sibling
methods) are stubbed. Covers the construction (the cache database, and no Service Portal client), the pure
subscription/OpenCelium helpers, the credential validation, and the CRUD delegations incl. their guard/error branches.
The manager reads and writes the cache only; seeding a miss from the portal is ``read_or_seed_cached_user``
"""
from datetime import datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.database.database_constants import DG_CACHE_DB
from cmdb.interface.cmdb_app import BaseCmdbApp
from cmdb.manager.system_manager.cached_user_manager import CachedUserManager
from cmdb.models.cached_user_model import CachedUserKey, CmdbCachedUser
from cmdb.open_celium import CachedOcIdType
from cmdb.errors.open_celium import OcNoSubError, OcMasterPwNotSetError
# -------------------------------------------------------------------------------------------------------------------- #

EMAIL: str = 'user@acme.com'
DB_NAME: str = 'db_acme'


def test_init_always_targets_the_cache_database() -> None:
    """
    The cache always lives in DG_CACHE_DB

    The `database` parameter exists only to keep the manager signature uniform - it is ignored, so a
    caller passing a tenant database still reads and writes the shared cache
    """
    with BaseCmdbApp(__name__).app_context():
        manager = CachedUserManager(MagicMock(), 'some_tenant_db')

    assert manager.db_name == DG_CACHE_DB
    assert manager.collection == CmdbCachedUser.COLLECTION


def test_init_builds_no_service_portal_client() -> None:
    """
    The manager owns the cache only

    It used to build a DgServicePortalManager at every construction - eighteen call sites, most of which never
    touch the portal - and in hosted cloud that construction raises without the portal's environment
    """
    with patch('cmdb.manager.system_manager.dg_service_portal_manager.DgServicePortalManager') as portal_cls, \
         BaseCmdbApp(__name__).app_context():
        manager = CachedUserManager(MagicMock())

    portal_cls.assert_not_called()
    assert not hasattr(manager, 'dg_sp_manager')


def _cached_user(**overrides: Any) -> dict[str, Any]:
    """Builds a minimal cached-user dict; overrides replace top-level keys."""
    user: dict[str, Any] = {
        'email': EMAIL,
        'password': 'secret',
        'subscriptions': [{'database': DB_NAME, 'api_key': 'k1', 'is_valid': True}],
    }
    user.update(overrides)
    return user


# -------------------------------------------------------------------------------------------------------------------- #
#                                               get_sub_by_db_name                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
def test_get_sub_by_db_name_returns_matching_subscription() -> None:
    """The subscription whose database matches is returned."""
    target = {'database': DB_NAME}
    user = {'subscriptions': [{'database': 'other'}, target]}

    assert CachedUserManager.get_sub_by_db_name(MagicMock(), user, DB_NAME) is target


def test_get_sub_by_db_name_returns_none_when_no_match() -> None:
    """No subscription for the database yields None."""
    user = {'subscriptions': [{'database': 'other'}]}

    assert CachedUserManager.get_sub_by_db_name(MagicMock(), user, DB_NAME) is None


def test_get_sub_by_db_name_tolerates_missing_subscriptions() -> None:
    """A cached user without a 'subscriptions' key yields None instead of raising."""
    assert CachedUserManager.get_sub_by_db_name(MagicMock(), {}, DB_NAME) is None


# -------------------------------------------------------------------------------------------------------------------- #
#                                                   get_oc_ids                                                        #
# -------------------------------------------------------------------------------------------------------------------- #
def test_get_oc_ids_returns_none_when_subscription_missing() -> None:
    """No matching subscription → None."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = None

    assert CachedUserManager.get_oc_ids(mock_self, {}, DB_NAME, CachedOcIdType.CONNECTORS) is None


def test_get_oc_ids_returns_none_when_no_opencelium_block() -> None:
    """A subscription without an 'opencelium' block → None."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = {'database': DB_NAME}

    assert CachedUserManager.get_oc_ids(mock_self, {}, DB_NAME, CachedOcIdType.CONNECTORS) is None


def test_get_oc_ids_returns_empty_list_when_key_absent() -> None:
    """An opencelium block without the requested id list → empty list (not None)."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = {'opencelium': {'connections': ['1']}}

    assert CachedUserManager.get_oc_ids(mock_self, {}, DB_NAME, CachedOcIdType.CONNECTORS) == []


def test_get_oc_ids_parses_ints_and_skips_bad_values() -> None:
    """String ids are coerced to int; unparseable entries are dropped."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = {'opencelium': {'schedules': ['1', 'x', '3']}}

    assert CachedUserManager.get_oc_ids(mock_self, {}, DB_NAME, CachedOcIdType.SCHEDULERS) == [1, 3]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                   oc_id_exists                                                      #
# -------------------------------------------------------------------------------------------------------------------- #
def test_oc_id_exists_false_when_ids_none() -> None:
    """A missing subscription (get_oc_ids None) → False."""
    mock_self = MagicMock()
    mock_self.get_oc_ids.return_value = None

    assert CachedUserManager.oc_id_exists(mock_self, {}, DB_NAME, CachedOcIdType.CONNECTORS, 5) is False


def test_oc_id_exists_reflects_membership() -> None:
    """The id is looked up in the resolved list."""
    mock_self = MagicMock()
    mock_self.get_oc_ids.return_value = [1, 2, 3]

    assert CachedUserManager.oc_id_exists(mock_self, {}, DB_NAME, CachedOcIdType.CONNECTORS, 2) is True
    assert CachedUserManager.oc_id_exists(mock_self, {}, DB_NAME, CachedOcIdType.CONNECTORS, 9) is False


# -------------------------------------------------------------------------------------------------------------------- #
#                                          master-password helpers                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
def test_get_master_pw_from_cached_raises_when_no_subscription() -> None:
    """No subscription for the database → OcNoSubError."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = None

    with pytest.raises(OcNoSubError):
        CachedUserManager.get_master_pw_from_cached(mock_self, _cached_user(), DB_NAME)


def test_get_master_pw_from_cached_clears_cache_and_raises_when_password_missing() -> None:
    """A subscription without a master password drops the cached user and raises OcMasterPwNotSetError."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = {'database': DB_NAME}

    with pytest.raises(OcMasterPwNotSetError):
        CachedUserManager.get_master_pw_from_cached(mock_self, _cached_user(), DB_NAME)

    mock_self.delete_cached_user.assert_called_once_with(EMAIL)


def test_get_master_pw_from_cached_returns_password() -> None:
    """The master password of the matching subscription is returned."""
    mock_self = MagicMock()
    mock_self.get_sub_by_db_name.return_value = {'masterPassword': 'topsecret'}

    assert CachedUserManager.get_master_pw_from_cached(mock_self, _cached_user(), DB_NAME) == 'topsecret'


def test_check_cached_master_password_compares_against_cached() -> None:
    """The cached master password is compared against the supplied one."""
    mock_self = MagicMock()
    mock_self.get_master_pw_from_cached.return_value = 'topsecret'

    assert CachedUserManager.check_cached_master_password(mock_self, _cached_user(), DB_NAME, 'topsecret') is True
    assert CachedUserManager.check_cached_master_password(mock_self, _cached_user(), DB_NAME, 'wrong') is False


def test_check_cached_master_password_handles_non_ascii_and_non_strings() -> None:
    """Non-ASCII passwords compare correctly; a non-string never matches."""
    mock_self = MagicMock()
    mock_self.get_master_pw_from_cached.return_value = 'Grüße-123456'

    assert CachedUserManager.check_cached_master_password(mock_self, _cached_user(), DB_NAME, 'Grüße-123456') is True
    assert CachedUserManager.check_cached_master_password(mock_self, _cached_user(), DB_NAME, 'Grüsse-123456') is False
    assert CachedUserManager.check_cached_master_password(mock_self, _cached_user(), DB_NAME, None) is False


# -------------------------------------------------------------------------------------------------------------------- #
#                                            get_validated_user_data                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
def test_get_validated_user_data_requires_api_key_when_flagged() -> None:
    """api_key_required with no api_key short-circuits to None without a cache lookup."""
    mock_self = MagicMock()

    assert CachedUserManager.get_validated_user_data(mock_self, EMAIL, 'secret', None, api_key_required=True) is None
    mock_self.get_cached_user.assert_not_called()


def test_get_validated_user_data_none_when_user_unknown() -> None:
    """An unknown cached user yields None."""
    mock_self = MagicMock()
    mock_self.get_cached_user.return_value = None

    assert CachedUserManager.get_validated_user_data(mock_self, EMAIL, 'secret', None) is None


def test_get_validated_user_data_none_on_password_mismatch() -> None:
    """A wrong password yields None."""
    mock_self = MagicMock()
    mock_self.get_cached_user.return_value = _cached_user()

    assert CachedUserManager.get_validated_user_data(mock_self, EMAIL, 'WRONG', None) is None


def test_get_validated_user_data_strips_api_keys_on_success() -> None:
    """A valid password returns the user with every subscription api_key removed."""
    mock_self = MagicMock()
    mock_self.get_cached_user.return_value = _cached_user()

    result = CachedUserManager.get_validated_user_data(mock_self, EMAIL, 'secret', None)

    assert result is not None
    assert all('api_key' not in sub for sub in result['subscriptions'])


def test_get_validated_user_data_keeps_only_matching_valid_subscription() -> None:
    """With an api key required, only the single valid subscription matching it is kept (key stripped)."""
    mock_self = MagicMock()
    mock_self.get_cached_user.return_value = _cached_user(subscriptions=[
        {'database': DB_NAME, 'api_key': 'good', 'is_valid': True},
        {'database': 'other', 'api_key': 'nope', 'is_valid': True},
    ])

    result = CachedUserManager.get_validated_user_data(mock_self, EMAIL, 'secret', 'good', api_key_required=True)

    assert result is not None
    assert len(result['subscriptions']) == 1
    assert result['subscriptions'][0]['database'] == DB_NAME
    assert 'api_key' not in result['subscriptions'][0]


def test_get_validated_user_data_none_when_api_key_has_no_valid_subscription() -> None:
    """An api key that matches no valid subscription yields None."""
    mock_self = MagicMock()
    mock_self.get_cached_user.return_value = _cached_user(subscriptions=[
        {'database': DB_NAME, 'api_key': 'good', 'is_valid': False},
    ])

    result = CachedUserManager.get_validated_user_data(mock_self, EMAIL, 'secret', 'good', api_key_required=True)

    assert result is None


# -------------------------------------------------------------------------------------------------------------------- #
#                                              CRUD delegations                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
def test_cached_user_exists_reflects_lookup() -> None:
    """cached_user_exists is True when the projection lookup returns a document."""
    mock_self = MagicMock()
    mock_self.dbm.find_one_by.return_value = {'public_id': 1}
    assert CachedUserManager.cached_user_exists(mock_self, EMAIL) is True

    mock_self.dbm.find_one_by.return_value = None
    assert CachedUserManager.cached_user_exists(mock_self, EMAIL) is False


def test_get_cached_user_returns_a_cache_hit() -> None:
    """A cache hit is the stored document, read by email from the cache collection."""
    mock_self = MagicMock()
    doc = _cached_user()
    mock_self.dbm.find_one_by.return_value = doc

    assert CachedUserManager.get_cached_user(mock_self, EMAIL) is doc
    assert mock_self.dbm.find_one_by.call_args.kwargs['filter'] == {'email': EMAIL}


def test_get_cached_user_answers_a_miss_with_none_and_writes_nothing() -> None:
    """A miss is None - the portal is the caller's business, and nothing is seeded here."""
    mock_self = MagicMock()
    mock_self.dbm.find_one_by.return_value = None

    assert CachedUserManager.get_cached_user(mock_self, EMAIL) is None
    mock_self.insert_cached_user.assert_not_called()
    mock_self.dbm.find_one_by.assert_called_once()


def test_insert_cached_user_stamps_creation_time_and_returns_id() -> None:
    """insert_cached_user sets a creation_time and returns the new public_id."""
    mock_self = MagicMock()
    mock_self.insert_item.return_value = 7
    data: dict[str, Any] = {'email': EMAIL}

    result = CachedUserManager.insert_cached_user(mock_self, data)

    assert result == 7
    assert 'creation_time' in data
    mock_self.insert_item.assert_called_once_with(data)


SEEDED_PUBLIC_ID: int = 11
SUPPLIED_PUBLIC_ID: int = 4


def _seed(data: dict[str, Any]) -> MagicMock:
    """Runs seed_cached_user on a mocked manager whose counter answers SEEDED_PUBLIC_ID; returns the manager"""
    mock_self = MagicMock()
    mock_self.dbm.get_next_public_id.return_value = SEEDED_PUBLIC_ID

    CachedUserManager.seed_cached_user(mock_self, EMAIL, data)

    return mock_self


def test_seed_cached_user_writes_on_insert_only_keyed_on_the_email() -> None:
    """One upsert by email whose only operator is $setOnInsert - a cached entry is left exactly as it is"""
    update = _seed({'password': 'p'}).dbm.update.call_args.kwargs

    assert update['criteria'] == {'email': EMAIL}
    assert update['upsert'] is True
    assert list(update['data']) == ['$setOnInsert']


def test_seed_cached_user_inserts_the_data_with_email_creation_time_and_a_fresh_public_id() -> None:
    """The inserted document is the data plus the email, a creation_time and a reserved public_id"""
    inserted: dict[str, Any] = _seed({'password': 'p'}).dbm.update.call_args.kwargs['data']['$setOnInsert']

    assert inserted['password'] == 'p'
    assert inserted['email'] == EMAIL
    assert isinstance(inserted['creation_time'], datetime)
    assert inserted['public_id'] == SEEDED_PUBLIC_ID


def test_seed_cached_user_keeps_a_supplied_public_id() -> None:
    """A payload that carries a public_id reserves none"""
    mock_self = _seed({'public_id': SUPPLIED_PUBLIC_ID})

    assert mock_self.dbm.update.call_args.kwargs['data']['$setOnInsert']['public_id'] == SUPPLIED_PUBLIC_ID
    mock_self.dbm.get_next_public_id.assert_not_called()


def test_seed_cached_user_leaves_the_callers_data_untouched() -> None:
    """The caller's dict is not stamped"""
    data: dict[str, Any] = {'password': 'p'}
    _seed(data)

    assert data == {'password': 'p'}


def test_update_cached_user_upserts_with_fresh_creation_time() -> None:
    """update_cached_user refreshes creation_time and upserts by email."""
    mock_self = MagicMock()
    sentinel = MagicMock(name='update_result')
    mock_self.dbm.update.return_value = sentinel
    data: dict[str, Any] = {'password': 'p'}

    result = CachedUserManager.update_cached_user(mock_self, EMAIL, data)

    assert result is sentinel
    assert 'creation_time' in data
    assert mock_self.dbm.update.call_args.kwargs['upsert'] is True


def test_update_cached_user_assigns_a_public_id_when_it_inserts() -> None:
    """
    An inserting upsert reserves a public_id for the new document (regression)

    The portal payload carries none and the collection holds the unique public_id index inherited from
    CmdbDAO, so without this the second inserting upsert was refused with a duplicate-key error
    """
    mock_self = MagicMock()
    mock_self.cached_user_exists.return_value = False
    mock_self.dbm.get_next_public_id.return_value = 42
    data: dict[str, Any] = {'password': 'p'}

    CachedUserManager.update_cached_user(mock_self, EMAIL, data)

    update_data = mock_self.dbm.update.call_args.kwargs['data']
    assert update_data['$setOnInsert'] == {'public_id': 42}
    assert update_data['$set'] is data
    assert mock_self.dbm.get_next_public_id.call_args.kwargs['inc_id'] is True


def test_update_cached_user_reserves_no_id_for_an_existing_entry() -> None:
    """A refresh of a cached entry consumes no public_id."""
    mock_self = MagicMock()
    mock_self.cached_user_exists.return_value = True

    CachedUserManager.update_cached_user(mock_self, EMAIL, {'password': 'p'})

    assert '$setOnInsert' not in mock_self.dbm.update.call_args.kwargs['data']
    mock_self.dbm.get_next_public_id.assert_not_called()


def test_update_cached_user_keeps_a_public_id_carried_by_the_payload() -> None:
    """A payload that already has a public_id is left alone (a $set/$setOnInsert conflict would fail)."""
    mock_self = MagicMock()

    CachedUserManager.update_cached_user(mock_self, EMAIL, {'public_id': 5, 'password': 'p'})

    assert '$setOnInsert' not in mock_self.dbm.update.call_args.kwargs['data']
    mock_self.cached_user_exists.assert_not_called()


def test_update_cached_user_api_key_requires_api_key() -> None:
    """A missing api key is rejected with ValueError."""
    with pytest.raises(ValueError):
        CachedUserManager.update_cached_user_api_key(MagicMock(), EMAIL, DB_NAME, '')


def test_update_cached_user_api_key_requires_subscription_database() -> None:
    """A missing subscription database is rejected with ValueError."""
    with pytest.raises(ValueError):
        CachedUserManager.update_cached_user_api_key(MagicMock(), EMAIL, '', 'key')


def test_update_cached_user_api_key_raises_when_user_missing() -> None:
    """An unknown cached user is rejected with ValueError."""
    mock_self = MagicMock()
    mock_self.dbm.find_one_by.return_value = None

    with pytest.raises(ValueError):
        CachedUserManager.update_cached_user_api_key(mock_self, EMAIL, DB_NAME, 'key')


def test_update_cached_user_api_key_raises_when_subscription_missing() -> None:
    """A user without the target subscription is rejected with ValueError."""
    mock_self = MagicMock()
    mock_self.dbm.find_one_by.return_value = _cached_user(subscriptions=[{'database': 'other'}])

    with pytest.raises(ValueError):
        CachedUserManager.update_cached_user_api_key(mock_self, EMAIL, DB_NAME, 'key')


def test_update_cached_user_api_key_sets_key_and_persists() -> None:
    """The matching subscription's api_key is set and the user is persisted without upsert."""
    mock_self = MagicMock()
    mock_self.dbm.find_one_by.return_value = _cached_user(
        subscriptions=[{'database': DB_NAME, 'api_key': 'old'}]
    )

    CachedUserManager.update_cached_user_api_key(mock_self, EMAIL, DB_NAME, 'newkey')

    persisted = mock_self.dbm.update.call_args.kwargs['data']
    assert persisted['subscriptions'][0]['api_key'] == 'newkey'
    assert mock_self.dbm.update.call_args.kwargs['upsert'] is False


def test_delete_cached_user_reflects_deleted_count() -> None:
    """delete_cached_user is True only when a document was removed."""
    mock_self = MagicMock()
    mock_self.dbm.delete.return_value = MagicMock(deleted_count=1)
    assert CachedUserManager.delete_cached_user(mock_self, EMAIL) is True

    mock_self.dbm.delete.return_value = MagicMock(deleted_count=0)
    assert CachedUserManager.delete_cached_user(mock_self, EMAIL) is False


def test_delete_multiple_cached_users_returns_the_deleted_count() -> None:
    """delete_multiple_cached_users answers how many documents were removed - the setup route logs it."""
    mock_self = MagicMock()
    mock_self.dbm.delete_many_raw.return_value = MagicMock(deleted_count=2)
    assert CachedUserManager.delete_multiple_cached_users(mock_self, [EMAIL, 'x@y']) == 2

    mock_self.dbm.delete_many_raw.return_value = MagicMock(deleted_count=0)
    assert CachedUserManager.delete_multiple_cached_users(mock_self, [EMAIL]) == 0


def test_delete_multiple_cached_users_hands_the_filter_over_as_one_dict() -> None:
    """The email list is the filter's $in, passed as the filter itself rather than spread as keyword arguments"""
    mock_self = MagicMock()
    mock_self.db_name = 'cache-db'
    mock_self.dbm.delete_many_raw.return_value = MagicMock(deleted_count=1)

    CachedUserManager.delete_multiple_cached_users(mock_self, [EMAIL])

    assert mock_self.dbm.delete_many_raw.call_args.kwargs == {
        'collection': CmdbCachedUser.COLLECTION,
        'db_name': 'cache-db',
        'filter_query': {CachedUserKey.EMAIL.value: {'$in': [EMAIL]}},
    }


def test_clear_cache_returns_deleted_count() -> None:
    """clear_cache returns the number of removed cached users."""
    mock_self = MagicMock()
    mock_self.dbm.delete_many_raw.return_value = MagicMock(deleted_count=5)

    assert CachedUserManager.clear_cache(mock_self) == 5


def test_clear_cache_deletes_with_a_match_all_filter() -> None:
    """
    clear_cache empties the collection (regression)

    It used to call ``delete_many(criteria={})``, whose filter is **kwargs - the criteria keyword
    became the filter FIELD, so the query was ``{'criteria': {}}`` and nothing was ever deleted
    """
    mock_self = MagicMock()
    mock_self.dbm.delete_many_raw.return_value = MagicMock(deleted_count=0)

    CachedUserManager.clear_cache(mock_self)

    assert mock_self.dbm.delete_many_raw.call_args.kwargs['filter_query'] == {}
