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
Helper functions for the OpenCelium connector REST routes

These consolidate the cache-first access checks that the cloud-mode connector handlers each performed inline. The
cache entry is read through ``read_or_seed_cached_user`` (seeded from the DG Service Portal once on a miss); a resolved
cached-user dict may be passed in to avoid re-reading it within a single request.

`build_connector_manager` is the same extraction the template and execution-log routes have: the
construction was written out at thirteen sites in this package, and on a hosted installation it is the
call that reads the OpenCelium master password (and refuses without one).
"""
from typing import Any

from flask import current_app

from cmdb.manager.manager_provider_model import ManagerProvider
from cmdb.manager import DgServicePortalManager, CachedUserManager
from cmdb.manager.open_celium_managers.oc_connector_manager import OcConnectorManager

from cmdb.open_celium import CachedOcIdType
from cmdb.models.cached_user_model import CachedSubscriptionKey

from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.open_celium_routes.oc_subscription_helper import (
    oc_id_in_subscription,
    read_or_seed_cached_user,
)
# -------------------------------------------------------------------------------------------------------------------- #


def build_connector_manager(request_user: CmdbUser) -> OcConnectorManager:
    """
    Builds the OcConnectorManager for the requesting user

    Every connector route needs the same two arguments - the process-wide database manager and the
    caller's database, which is what selects the OpenCelium installation and its credentials

    Args:
        request_user (CmdbUser): The user making the request; its database scopes the manager

    Raises:
        OcConnectorMasterPasswordError: On a hosted installation carrying no master password

    Returns:
        OcConnectorManager: The manager to talk to OpenCelium with
    """
    return OcConnectorManager(current_app.database_manager, ManagerProvider.tenant_database(request_user))


def connector_in_subscription(
    request_user: CmdbUser,
    connector_id: int,
    cached_user_manager: CachedUserManager,
    dg_sp_manager: DgServicePortalManager,
    cached_user: dict[str, Any] | None = None,
) -> bool:
    """
    Checks whether an OpenCelium connector belongs to the requesting user's subscription

    The connector case of ``oc_id_in_subscription``: the user's cache entry is read (seeded from the DG Service
    Portal once on a miss) and the id looked up in it. Pass an already-resolved `cached_user` to reuse it instead
    of re-reading the cache.

    Args:
        request_user (CmdbUser): The user making the request (its email + database scope the check)
        connector_id (int): The OpenCelium connector id to validate
        cached_user_manager (CachedUserManager): Manager used to read the cached user / check ids
        dg_sp_manager (DgServicePortalManager): Manager used for the Service Portal fallback
        cached_user (dict[str, Any] | None): An already-resolved cached user, or None to resolve it here

    Returns:
        bool: True if the connector belongs to the user's subscription, otherwise False
    """
    return oc_id_in_subscription(
        request_user, CachedOcIdType.CONNECTORS, connector_id, cached_user_manager, dg_sp_manager, cached_user,
    )


def validate_master_password(
    request_user: CmdbUser,
    provided_pw: str,
    cached_user_manager: CachedUserManager,
    dg_sp_manager: DgServicePortalManager,
    cached_user: dict[str, Any] | None = None,
) -> bool:
    """
    Validates the OpenCelium master password against the cache (preferred) or the Service Portal

    The cache is used only when the user's subscription carries a cached master password; otherwise the Service
    Portal verifies the password against its stored hash. An empty password is never valid

    Pass an already-resolved `cached_user` to reuse it instead of re-reading the cache.

    Args:
        request_user (CmdbUser): The user making the request
        provided_pw (str): The master password to validate
        cached_user_manager (CachedUserManager): Manager used for the cached password check
        dg_sp_manager (DgServicePortalManager): Manager used for the Service Portal fallback
        cached_user (dict[str, Any] | None): An already-resolved cached user, or None to resolve it here

    Returns:
        bool: True if the master password is valid for the user's subscription, otherwise False
    """
    if not provided_pw:
        return False

    if cached_user is None:
        cached_user = read_or_seed_cached_user(cached_user_manager, dg_sp_manager, request_user.email)

    # The cache only holds a master password where the portal sent one. The current Service Portal never sends
    # it (it keeps only a hash), so a cached entry without one is checked by the portal instead of failing
    if cached_user:
        sub: dict[str, Any] | None = cached_user_manager.get_sub_by_db_name(cached_user, request_user.database)

        if sub and sub.get(CachedSubscriptionKey.MASTER_PASSWORD):
            return cached_user_manager.check_cached_master_password(
                cached_user,
                request_user.database,
                provided_pw,
            )

    return dg_sp_manager.check_master_pw(
        provided_pw,
        request_user.email,
        request_user.database,
    )


def get_accessible_connector_ids(
    request_user: CmdbUser,
    cached_user_manager: CachedUserManager,
    dg_sp_manager: DgServicePortalManager,
) -> list[int] | None:
    """
    Returns the OpenCelium connector ids visible to the requesting user (cloud mode)

    Reads the ids from the user's cache first and falls back to the DG Service Portal on a cache miss.

    Args:
        request_user (CmdbUser): The user whose accessible connector ids are resolved
        cached_user_manager (CachedUserManager): Manager used to read the cached user / ids
        dg_sp_manager (DgServicePortalManager): Manager used for the Service Portal fallback

    Returns:
        list[int] | None: The accessible connector ids, or None/empty when the user has none
    """
    cached_user = read_or_seed_cached_user(cached_user_manager, dg_sp_manager, request_user.email)

    if cached_user:
        return cached_user_manager.get_oc_ids(
            cached_user,
            request_user.database,
            CachedOcIdType.CONNECTORS,
        ) or []

    return dg_sp_manager.get_connector_ids(request_user.email, request_user.database)
