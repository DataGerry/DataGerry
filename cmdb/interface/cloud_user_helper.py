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
The cloud user: who a hosted-cloud request or login belongs to, and the tenant it lands in

Every cloud entry point - the login (`auth_helper.cloud_login`) and an x-api-key or Basic request
(`route_utils.verify_api_access`) - asks the Service Portal through `check_user_in_service_portal`, which answers
from the process-wide user cache when it can (`get_cached_user_manager`) and keeps that cache in step with the portal.
The rest is what a login of a tenant needs: its database set up when it carries no stamp (`ensure_tenant_database`, one
setup at a time per tenant), its user stored (`ensure_tenant_user` - a new one in the group the subscription's
`is_admin` flag names, `new_user_group_ids`), and the stored user read back
(`retrieve_user`). In local mode (`--cloud --local`) the portal is replaced by a JSON file of test users.

The portal's answer is a user dict with a `subscriptions` list - the shape the user cache stores - so its keys are read
through the model enums: `CmdbUserKey` for the user's own fields (email, user_name, password), `CachedUserKey` for a
cached user and the `subscriptions` list, `CachedSubscriptionKey` for one subscription's fields.

Nothing here imports `route_utils`, which imports this module for `verify_api_access`
"""
import os
import json
from logging import Logger, getLogger
from datetime import datetime, timezone
from typing import Any
import requests
from flask import current_app

from cmdb.database.database_services import DatabaseUpdater, bring_database_up_to_date
from cmdb.database.database_services.database_services_constants import TenantSetupLock
from cmdb.framework.person_sync.sync_hooks import sync_user_outside_request
from cmdb.manager.system_manager.settings_manager import SettingsManager
from cmdb.manager.system_manager.settings_section_lock import SectionLockSpec, settings_section_lock
from cmdb.manager import (
    UsersManager,
    SecurityManager,
    CachedUserManager,
)

from cmdb.security.auth.login_name import normalize_login_email

from cmdb.models.cached_user_model import CachedSubscriptionKey, CachedUserKey
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID, USER_GROUP_ID
from cmdb.models.user_model import CmdbUser, CmdbUserKey

from cmdb.errors.security import (
    InvalidCloudUserError,
    NoAccessTokenError,
    PortalAdminFlagMissingError,
    MissingApiKeyError,
    RequestTimeoutError,
    RequestError,
)
from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.users_manager import UsersManagerInsertError, UsersManagerUpdateError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #

def get_cached_user_manager() -> CachedUserManager:
    """
    Builds a CachedUserManager for the process-wide cloud user cache

    **Why this is not `ManagerProvider.get_manager`.** Every other manager is resolved there, and this
    one deliberately is not: the cache does not live in a tenant's database. `CachedUserManager`
    ignores the database argument entirely - its collection is always `DG_CACHE_DB` - so the tenant
    name `ManagerProvider` would pass is discarded, and `get_manager` REQUIRES a request_user in cloud
    mode, which the login path (`check_user_in_service_portal`) cannot supply: nobody is authenticated
    yet. That is why `ManagerType` carries no entry for it

    Called from the login path, the /setup routes and the OpenCelium routes; keeping it in one place
    makes a change to how the cache is reached one edit rather than one per caller

    Returns:
        CachedUserManager: A manager bound to this process' database handle and the cache database
    """
    return CachedUserManager(current_app.database_manager)


def check_user_in_service_portal(
    email: str,
    password: str,
    x_api_key: str | None = None,
    api_key_required: bool = False
) -> dict[str, Any] | None:
    """Check if a user exists in the service portal

    The email is normalised first (stripped and lower-cased), whatever spelling the caller submitted.
    This function verifies user credentials in two modes:
    - **Local mode**: Loads test users from a JSON file and verifies credentials
    - **Cloud mode**: Validates user credentials via the service portal

    Args:
        email (str): The user's email address
        password (str): The user's password
        x_api_key (str | None): API key for authentication. Defaults to None
        api_key_required (bool): When True, the request is rejected unless an ``x_api_key`` is supplied

    Raises:
        NoAccessTokenError: If the service portal authentication fails due to a missing access token
        InvalidCloudUserError: If the user is invalid in the cloud authentication system
        RequestTimeoutError: If the authentication request times out
        RequestError: For general request failures
        MissingApiKeyError: If the portal requires an x-api-key the request did not send

        Any other error - a failed read or write of the user cache, a key the password HMAC cannot be computed without -
        propagates as itself, unwrapped

    Returns:
        dict | None: A dictionary representing the user if authentication is successful, otherwise None. Its
            ``password`` is always the password's HMAC, never the plaintext - in both modes - so a caller that
            stores it (``ensure_tenant_user``) stores a digest the user's password can be verified against
    """
    # Every cloud entry point funnels through here, so the portal and the user cache always see the
    # same spelling of one address - see cmdb.security.auth.login_name
    email = normalize_login_email(email)

    if current_app.local_mode:
        local_user: dict[str, Any] | None = _load_local_test_user(email, password)

        # The fixture holds the plaintext; the answer carries its HMAC, as the portal path's does
        if local_user:
            local_user[CmdbUserKey.PASSWORD.value] = SecurityManager(current_app.database_manager).generate_hmac(
                local_user[CmdbUserKey.PASSWORD.value]
            )

        return local_user

    # Validation through service portal. Nothing here is caught: every error - a portal refusal, a failed cache
    # read - reaches the caller as itself, so the caller's own except arms decide its answer
    # Early out if no api_key is provided when it is required
    if api_key_required and not x_api_key:
        return None

    cached_user_manager: CachedUserManager = get_cached_user_manager()
    security_manager = SecurityManager(current_app.database_manager)

    user_exists_in_cache = cached_user_manager.cached_user_exists(email)
    # 1. Check cache first
    if user_exists_in_cache:
        cached_user: dict[str, Any] | None = cached_user_manager.get_validated_user_data(
                                                                email,
                                                                security_manager.generate_hmac(password),
                                                                x_api_key,
                                                                api_key_required
                                                            )

        # An entry cached before the portal sent `is_admin` would refuse a new tenant user - ask the portal instead
        if cached_user and carries_admin_flags(cached_user):
            return cached_user

    # 2. Not cached or invalid data → validate against portal, then sync the cache
    user_data: dict[str, Any] = validate_subscription_user(email, password, x_api_key, api_key_required)

    if user_data:
        user_data[CmdbUserKey.PASSWORD.value] = security_manager.generate_hmac(user_data[CmdbUserKey.PASSWORD.value])

        if api_key_required and x_api_key:
            _sync_api_cached_user(
                cached_user_manager, security_manager, email, password, x_api_key,
                user_data, user_exists_in_cache
            )
        else:
            _sync_frontend_cached_user(cached_user_manager, email, user_data, user_exists_in_cache)

    return user_data


def _load_local_test_user(email: str, password: str) -> dict[str, Any] | None:
    """
    Validates credentials against the local ``etc/test_users.json`` fixture (local mode only)

    Args:
        email (str): The user's email address (key into the fixture)
        password (str): The user's password to match

    Returns:
        dict[str, Any] | None: The matching test user, or None when unknown / wrong password / on error
    """
    try:
        with open('etc/test_users.json', 'r', encoding='utf-8') as users_file:
            users_data = json.load(users_file)

        user = users_data.get(email)

        if user and user[CmdbUserKey.PASSWORD.value] == password:
            return user

        return None
    except Exception as err:
        LOGGER.debug("[_load_local_test_user] Exception: %s, Type: %s", err, type(err))
        return None


def _sync_api_cached_user(
    cached_user_manager: CachedUserManager,
    security_manager: SecurityManager,
    email: str,
    password: str,
    x_api_key: str,
    user_data: dict[str, Any],
    user_exists_in_cache: bool,
) -> None:
    """
    Syncs the cached user for an external-API (x-api-key) login

    The portal returns a single subscription for an API login. An already-cached user just gets the
    api_key stamped onto the matching subscription; an uncached user is only created when its database
    exists, and then from the FULL subscription list (a second portal call) with the api_key applied.
    The entry is written as an upsert keyed on the email: requests with the same credentials can run this
    concurrently, and the "not cached" answer read before the two portal calls is stale by the write - a plain
    insert would lose to the first request's entry on the unique email index.
    The password of a newly cached user is HMAC-hashed before storage so it matches what
    `CachedUserManager.get_validated_user_data` compares against (which hashes the login password) -
    otherwise the cached entry never validates and every request falls back to the portal.

    Args:
        cached_user_manager (CachedUserManager): The cached-user store
        security_manager (SecurityManager): Used to HMAC the password before it is cached
        email (str): The user's email
        password (str): The user's (plain) password, for the full-subscription portal call
        x_api_key (str): The API key to associate with the matching subscription
        user_data (dict[str, Any]): The single-subscription user data from the portal
        user_exists_in_cache (bool): Whether the user is already cached
    """
    target_db = user_data[CachedUserKey.SUBSCRIPTIONS.value][0][CachedSubscriptionKey.DATABASE.value]

    if user_exists_in_cache:
        # A cached entry whose password is the current HMAC only lacked this api_key (frontend-first
        # then API case) - just stamp the key. Otherwise the entry is stale (e.g. a plaintext password
        # rather than its HMAC), so drop it and fall through to recreate it correctly.
        if _cached_password_is_current(cached_user_manager, security_manager, email, password):
            cached_user_manager.update_cached_user_api_key(email, target_db, x_api_key)
            return

        cached_user_manager.delete_cached_user(email)

    # Only create if the user's database exists
    if not check_db_exists(target_db):
        return

    # External API returns one subscription, so re-fetch the full subscription list to cache
    full_user_data: dict[str, Any] = validate_subscription_user(email, password)

    if full_user_data:
        # Store the password as its HMAC (the cache validation hashes the login password to compare)
        full_user_data[CmdbUserKey.PASSWORD.value] = security_manager.generate_hmac(
            full_user_data[CmdbUserKey.PASSWORD.value]
        )

        for sub in full_user_data[CachedUserKey.SUBSCRIPTIONS.value]:
            if sub[CachedSubscriptionKey.DATABASE.value] == target_db:
                sub[CachedSubscriptionKey.API_KEY.value] = x_api_key
                break

        cached_user_manager.update_cached_user(email, full_user_data)


def _cached_password_is_current(
    cached_user_manager: CachedUserManager,
    security_manager: SecurityManager,
    email: str,
    password: str,
) -> bool:
    """
    Reports whether the cached user's stored password is the current HMAC of the login password

    Used to distinguish a still-valid cached entry (only missing an api_key) from a stale one that must
    be rewritten - e.g. an entry still holding a plaintext password rather than its HMAC.

    Args:
        cached_user_manager (CachedUserManager): The cached-user store
        security_manager (SecurityManager): Used to HMAC the login password for comparison
        email (str): The user's email
        password (str): The (plain) login password to hash and compare

    Returns:
        bool: True if a cached entry exists and its stored password equals the HMAC of the login password
    """
    cached_user = cached_user_manager.get_cached_user(email)

    return bool(cached_user) and (
        cached_user.get(CachedUserKey.PASSWORD.value) == security_manager.generate_hmac(password)
    )


def _sync_frontend_cached_user(
    cached_user_manager: CachedUserManager,
    email: str,
    user_data: dict[str, Any],
    user_exists_in_cache: bool,
) -> None:
    """
    Syncs the cached user for a frontend login (all subscriptions cached)

    A new user is cached as-is; an existing cached user is refreshed with the fresh subscription data,
    restoring any api_key that was previously stored for a given database. Both are upserts keyed on the email,
    so a concurrent request that cached the user first is overwritten rather than answered with a duplicate key

    Args:
        cached_user_manager (CachedUserManager): The cached-user store
        email (str): The user's email
        user_data (dict[str, Any]): The full (all-subscriptions) user data from the portal
        user_exists_in_cache (bool): Whether the user is already cached
    """
    if not user_exists_in_cache:
        cached_user_manager.update_cached_user(email, user_data)
        return

    cached_user = cached_user_manager.get_cached_user(email)

    if not cached_user:
        return

    # Restore any previously-cached api_key onto the matching fresh subscription
    cached_api_keys: dict[Any, Any] = {
        sub[CachedSubscriptionKey.DATABASE.value]: sub.get(CachedSubscriptionKey.API_KEY.value)
        for sub in cached_user.get(CachedUserKey.SUBSCRIPTIONS.value, [])
        if sub.get(CachedSubscriptionKey.API_KEY.value)
    }

    for sub in user_data[CachedUserKey.SUBSCRIPTIONS.value]:
        if sub[CachedSubscriptionKey.DATABASE.value] in cached_api_keys:
            sub[CachedSubscriptionKey.API_KEY.value] = cached_api_keys[sub[CachedSubscriptionKey.DATABASE.value]]

    cached_user_manager.update_cached_user(email, user_data)


def check_db_exists(db_name: str) -> bool:
    """
    This function checks if a given database name exists within the current database manager

    Args:
        db_name (str): The name of the database to check

    Returns:
        bool: True if the database exists, False otherwise
    """
    return current_app.database_manager.check_database_exists(db_name)


TENANT_SETUP_LOCK: SectionLockSpec = SectionLockSpec(
    section=TenantSetupLock.SECTION,
    label=TenantSetupLock.LABEL,
    ttl_seconds=TenantSetupLock.TTL_SECONDS,
    attempts=TenantSetupLock.ATTEMPTS,
    retry_wait_seconds=TenantSetupLock.RETRY_WAIT_SECONDS,
)


def tenant_database_is_stamped(db_name: str) -> bool:
    """
    Whether the tenant database carries an update stamp - set up completely at least once

    One read of the tenant's settings, nothing written; a missing database reads as unstamped

    Args:
        db_name (str): The tenant database

    Returns:
        bool: True when the stamp is stored
    """
    return DatabaseUpdater(current_app.database_manager, db_name).read_stored_update_version() is not None


def ensure_tenant_database(db_name: str, user_id: Any) -> None:
    """
    Sets the tenant database up when it carries no stamp - a new tenant, or one whose first setup did not finish

    A stamped tenant costs one read and nothing else; its migrations run at startup. An unstamped one is set up the
    way every database is (`bring_database_up_to_date`: validate, then stamp a database without data), under the
    tenant's setup lock (`TENANT_SETUP_LOCK`): a second login of the same tenant waits for the first one's setup
    instead of running it again beside it, and finds the stamp when it gets the lock. Decided by the stamp, not by
    whether the database exists - a setup that failed halfway leaves a database without a stamp, set up again here
    rather than served half-built until the next restart

    Args:
        db_name (str): The tenant database
        user_id (Any): Who is logging in, stored with the lock for the log

    Raises:
        SettingsSectionLockHeldError: When another login held the setup lock at every attempt - the setup did not run
    """
    if tenant_database_is_stamped(db_name):
        return

    database_manager = current_app.database_manager

    with settings_section_lock(SettingsManager(database_manager, db_name), TENANT_SETUP_LOCK, user_id):
        if not tenant_database_is_stamped(db_name):
            bring_database_up_to_date(database_manager, db_name)


def carries_admin_flags(user_data: dict[str, Any]) -> bool:
    """
    Whether every subscription of a portal answer carries the boolean `is_admin` flag

    A cached answer stored before the portal sent the flag lacks it; such an entry is not used, so the portal is asked
    again (``check_user_in_service_portal``)

    Args:
        user_data (dict[str, Any]): A portal answer or its cached copy

    Returns:
        bool: True when each entry of its subscriptions holds a boolean ``is_admin``
    """
    subscriptions: Any = user_data.get(CachedUserKey.SUBSCRIPTIONS.value)

    if not isinstance(subscriptions, list):
        return False

    return all(
        isinstance(subscription, dict) and isinstance(subscription.get(CachedSubscriptionKey.IS_ADMIN.value), bool)
        for subscription in subscriptions
    )


def new_user_group_ids(subscription: dict[str, Any]) -> list[int]:
    """
    The groups of a user the tenant does not hold yet, from the portal's `is_admin` flag of the subscription

    Args:
        subscription (dict[str, Any]): The subscription the user logs into

    Raises:
        PortalAdminFlagMissingError: When the subscription carries no ``is_admin``, or one that is not a boolean

    Returns:
        list[int]: The administrator group when the flag is true, the default user group when it is false
    """
    is_admin: Any = subscription.get(CachedSubscriptionKey.IS_ADMIN.value)

    if not isinstance(is_admin, bool):
        raise PortalAdminFlagMissingError(
            f"The subscription '{subscription.get(CachedSubscriptionKey.DATABASE.value)}' carries no boolean "
            f"'{CachedSubscriptionKey.IS_ADMIN.value}': {is_admin!r}"
        )

    return [ADMIN_GROUP_ID] if is_admin else [USER_GROUP_ID]


def ensure_tenant_user(user_data: dict[str, Any], subscription: dict[str, Any]) -> None:
    """
    Ensures the portal user exists in a subscription's database (cloud mode)

    A user the tenant does not hold yet is created in the groups the subscription's ``is_admin`` flag names
    (``new_user_group_ids``: the administrator group when true, the default user group when false); without a boolean
    flag nothing is created and ``PortalAdminFlagMissingError`` is raised. A stored user keeps their groups - the flag
    is not read for them, the groups are the tenant's to manage - and only gets the database, api_level and
    config_items_limit from the subscription. The user is looked up by email, and mirrored into its person afterwards
    (``sync_user_outside_request``, which never fails the login). A created user stores
    ``user_data['password']`` AS GIVEN: it is already the password's HMAC (``check_user_in_service_portal``
    answers it so), and hashing it again stored a digest no password could ever match. Both numbers
    are converted with int() once, before either branch, so a created and an updated user store the
    same type - a string limit on the user would make every later limit check fail with a TypeError

    **A failed read of the existing user is not "no such user".** It propagates as itself, so nothing is created:
    reading the failure as absence stored a second user with the same email. A database outage or lock timeout
    propagates as itself too (the app answers 503 / 423); only the write's own failures are the insert error

    Args:
        user_data (dict[str, Any]): The portal user data (email, user_name, and password as its HMAC)
        subscription (dict[str, Any]): The subscription providing database, api_level, config_item_limit and is_admin

    Raises:
        PortalAdminFlagMissingError: If the user is new and the subscription carries no boolean is_admin
        UsersManagerGetError: If reading the existing user fails
        UsersManagerInsertError: If creating/updating the user fails, including a subscription
            whose api_level or config_item_limit is not a number and portal data without a user_name
        DocumentNetworkError: When the database server was lost
        DocumentLockTimeoutError: When a lock timed out
    """
    users_manager = UsersManager(current_app.database_manager, subscription[CachedSubscriptionKey.DATABASE.value])

    try:
        api_level: int = int(subscription[CachedSubscriptionKey.API_LEVEL.value])
        config_items_limit: int = int(subscription[CachedSubscriptionKey.CONFIG_ITEM_LIMIT.value])
    except (KeyError, TypeError, ValueError) as err:
        raise UsersManagerInsertError(err) from err

    tenant_user: CmdbUser | None = users_manager.get_user_by(
        {CmdbUserKey.EMAIL.value: user_data[CmdbUserKey.EMAIL.value]}
    )
    # Decided before the write's try: a missing flag is the portal's, never an insert failure
    group_ids: list[int] | None = None if tenant_user else new_user_group_ids(subscription)

    try:
        if not tenant_user:
            tenant_user = CmdbUser(
                public_id=users_manager.get_next_public_id(inc_id=True),
                user_name=user_data[CmdbUserKey.USER_NAME.value],
                email=user_data[CmdbUserKey.EMAIL.value],
                database=subscription[CachedSubscriptionKey.DATABASE.value],
                active=True,
                api_level=api_level,
                config_items_limit=config_items_limit,
                group_ids=group_ids,
                registration_time=datetime.now(timezone.utc),
                password=user_data[CmdbUserKey.PASSWORD.value],
            )
            users_manager.insert_user(tenant_user, id_from_counter=True)
        else:  # Update the database, api-level and config_items_limit of user
            tenant_user.api_level = api_level
            tenant_user.database = subscription[CachedSubscriptionKey.DATABASE.value]
            tenant_user.config_items_limit = config_items_limit

            users_manager.update_user(tenant_user.get_public_id(), tenant_user)
    except (UsersManagerInsertError, UsersManagerUpdateError, BaseManagerGetError, KeyError) as err:
        LOGGER.error("[ensure_tenant_user] %s: %s", type(err).__name__, err)
        raise UsersManagerInsertError(err) from err

    # The user is mirrored into its person - never failing the login
    sync_user_outside_request(current_app.database_manager, subscription[CachedSubscriptionKey.DATABASE.value],
                              tenant_user)


def retrieve_user(user_data: dict[str, Any], database: str) -> CmdbUser | None:
    """
    Retrieves a user from the specified database based on the provided user data

    Args:
        user_data (dict[str, Any]): The portal user data; its ``email`` is looked up
        database (str): The tenant database to read

    Raises:
        UsersManagerGetError: When the stored user cannot be read - a server fault, never "no such user"
        DocumentNetworkError: When the database server was lost
        DocumentLockTimeoutError: When a lock timed out

    Returns:
        CmdbUser | None: The matching user, or None when the tenant holds none
    """
    return UsersManager(current_app.database_manager, database).get_user_by(
        {CmdbUserKey.EMAIL.value: user_data[CmdbUserKey.EMAIL.value]}
    )


def validate_subscription_user(
    email: str,
    password: str,
    x_api_key: str | None = None,
    api_key_required: bool = False
) -> dict[str, Any]:
    """
    Validates user credentials against the DataGerry service portal

    Posts the credentials (and optionally the API key) to the portal's auth endpoint and returns the
    portal's user payload on success. The endpoint switches to ``/datagerry/auth/subscription`` when an
    ``x_api_key`` is supplied

    Args:
        email (str): The user's email address
        password (str): The user's password
        x_api_key (str | None): API key for a subscription-scoped login. Defaults to None
        api_key_required (bool): When True, the request is rejected unless an ``x_api_key`` is supplied

    Raises:
        MissingApiKeyError: If an API key is required but not provided
        NoAccessTokenError: If the ``X-ACCESS-TOKEN`` env var is not set
        RequestError: If no portal URL is configured or the request fails
        RequestTimeoutError: If the portal request times out
        InvalidCloudUserError: If the portal rejects the credentials

    Returns:
        dict[str, Any]: The portal's user payload on successful authentication
    """
    if api_key_required and not x_api_key:
        raise MissingApiKeyError("No API-KEY provided!")

    x_access_token: str | None = os.getenv("X-ACCESS-TOKEN")

    if not x_access_token:
        raise NoAccessTokenError("No x-access-token provided!")

    headers: dict[str, str] = {
        "x-access-token": x_access_token
    }

    base_url: str | None = os.getenv("DG_SP_BASE_URL")
    target: str = f"{base_url}/datagerry/auth"

    payload: dict[str, str] = {
        "email": email,
        "password": password
    }

    if x_api_key:
        payload['x-api-key'] = x_api_key

        target: str = f"{base_url}/datagerry/auth/subscription"

    try:
        response = requests.post(target, headers=headers, json=payload, timeout=3)

        if response.status_code == 200:
            return response.json()

        try:
            err_msg = response.json().get("message", response.text)
        except ValueError:
            err_msg: str = response.text
        raise InvalidCloudUserError(err_msg)
    except requests.exceptions.Timeout as err:
        raise RequestTimeoutError(err) from err
    except requests.exceptions.RequestException as err:
        raise RequestError(err) from err
