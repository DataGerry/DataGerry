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
Helper for the CmdbWebhook routes: validating the request parameters and emitting webhook events

Two roles, both belonging to the caller/helper layer rather than to a manager:

* ``parse_webhook_params`` normalises and validates what the create/update routes receive - the
  JSON body, with the query string as a fallback for any key the body leaves out. It checks the
  semantics the document schema can not express (non-blank name and url, a fetchable http(s) URL,
  known event types, a strict ``active`` flag) and then holds the normalised document against
  ``CmdbWebhook.SCHEMA``, so every stored webhook satisfies its own schema.
* ``send_webhook_event`` notifies the configured CmdbWebhooks and records a CmdbWebhookEvent per
  delivery. The orchestration spans two domains (reading the CmdbWebhooks and writing the events), so
  it cannot live inside a manager - a manager must not depend on another manager. Both managers are
  resolved here from the request user, mirroring the calculate_risk_matrix(request_user) pattern.

Delivery rules worth knowing before changing anything here:

* **Each delivery is independent.** The POST and the event insert of one webhook are guarded on their
  own, so a webhook whose target times out can neither stop the webhooks after it nor suppress its own
  log entry. Every attempt produces a CmdbWebhookEvent, including a failed one - a delivery log that
  only recorded successes could not answer the one question it exists for.
* **Delivery does not block the write.** The webhooks are read on the request thread (one query) and
  the HTTP calls are handed to a small shared pool, because ``send_webhook_event`` is called inline
  from the object create / update / delete flows in ``objects_helper``. Delivering synchronously would
  make every object save wait up to the request timeout for every active webhook.
* **Any 2xx counts as delivered**, not only ``200``; a redirect is never followed, so a 3xx is not delivered.
* **Only what the owner may read.** A webhook's owner is the user who last saved it; an event about an object is
  sent only to the webhooks whose owner may READ the object's type (``webhook_delivery_scope``), and a skipped
  delivery leaves no event.
* **Only public destinations.** A URL whose host resolves to a non-public address is refused when the webhook is
  saved and again before every delivery (``webhook_destination``), because the server itself sends the request
  from inside the installation's network.
"""
from logging import Logger, getLogger
from typing import Any
from ast import literal_eval
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
import json
from datetime import datetime, timezone

from cerberus import Validator  # type: ignore
from flask import abort
import requests

from cmdb.database.json_codec import default
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager import TypesManager, UsersManager, WebhooksManager, WebhooksEventManager
from cmdb.framework.object_icon_values import without_icon_data
from cmdb.interface.rest_api.routes.webhook_routes.webhook_destination import (
    configured_allowed_hosts,
    refused_destination_reason,
)
from cmdb.interface.rest_api.routes.webhook_routes.webhook_delivery_scope import (
    event_type_id,
    scope_webhooks_to_owners,
)

from cmdb.class_schema.write_schema_helper import build_write_schema
from cmdb.models.user_model import CmdbUser
from cmdb.models.webhook_model.cmdb_webhook_model import CmdbWebhook
from cmdb.models.webhook_model.webhook_event_type_enum import WebhookEventType
from cmdb.utils import request_cache, str_to_bool
from cmdb.interface.blueprints.schema_error_format import describe_schema_errors
from cmdb.interface.rest_api.routes.webhook_routes.webhook_constants import (
    EVENT_TYPE_CACHE_KEY,
    SUBSCRIBED_WEBHOOKS_CACHE_KEY,
    WEBHOOK_OWNERS_CACHE_KEY,
    WEBHOOK_ACTIVE_DEFAULT,
    WEBHOOK_ACTIVE_INVALID_MSG,
    WEBHOOK_ALLOWED_URL_SCHEMES,
    WEBHOOK_DELIVERED_STATUS_MAX,
    WEBHOOK_DELIVERED_STATUS_MIN,
    WEBHOOK_DISPATCH_MAX_WORKERS,
    WEBHOOK_DISPATCH_THREAD_PREFIX,
    WEBHOOK_EVENT_TYPES_INVALID_MSG,
    WEBHOOK_EVENT_TYPES_NOT_A_LIST_MSG,
    WEBHOOK_EVENT_TYPES_UNKNOWN_MSG,
    WEBHOOK_FIELD_REQUIRED_MSG,
    WEBHOOK_NO_RESPONSE_CODE,
    WEBHOOK_REQUEST_TIMEOUT_SECONDS,
    WEBHOOK_TEXT_NOT_A_STRING_MSG,
    WEBHOOK_URL_NO_HOST_MSG,
    WEBHOOK_URL_DESTINATION_MSG,
    EVENT_TYPE_PROJECTION,
    WEBHOOK_URL_SCHEME_MSG,
)
from cmdb.models.webhook_model.webhook_constants import WebhookKey
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

#: Shared pool the deliveries are handed to. A ThreadPoolExecutor starts no thread until the first
#: submit, so holding it at module level costs nothing when no webhook is configured
DISPATCH_EXECUTOR: ThreadPoolExecutor = ThreadPoolExecutor(
    max_workers=WEBHOOK_DISPATCH_MAX_WORKERS,
    thread_name_prefix=WEBHOOK_DISPATCH_THREAD_PREFIX,
)

#: The document schema minus the server-owned public_id: what a webhook write has to satisfy
WEBHOOK_WRITE_SCHEMA: dict[str, Any] = build_write_schema(CmdbWebhook.SCHEMA)

# ------------------------------------------------ REQUEST PARAMETERS ------------------------------------------------ #

def parse_webhook_params(params: dict[str, Any]) -> None:
    """
    Normalises and validates a CmdbWebhook write payload in place

    The payload is what ``read_write_payload`` merged: the JSON body, which arrives typed, with the
    query string filling any key the body leaves out, where every value is text. Both spellings are
    accepted here, and the result is the typed document:

    - ``name`` and ``url`` must be present, text and non-blank (a webhook with no URL is one whose
      every delivery fails)
    - ``url`` must carry an allowed scheme and a host: the server itself fetches this URL
    - ``event_types`` must be a non-empty **list** of known ``WebhookEventType`` values - a JSON list,
      or its text spelling from a query string. ``literal_eval`` alone happily returns an int or a
      dict, either of which would be stored and produce a webhook that silently never matches an event
    - ``active`` is a bool or the text 'true' / 'false'; left out, it is ``WEBHOOK_ACTIVE_DEFAULT``

    The normalised document is then held against ``CmdbWebhook.SCHEMA`` (minus the server-owned
    public_id), so what is stored always satisfies the model's own schema. The checks above are
    stricter than the schema, so a refusal at that last step means the two have drifted apart

    Args:
        params (dict[str, Any]): The merged request payload to normalise, modified in place

    Raises:
        HTTPException: 400 when a required parameter is missing, blank or not text, when the URL is
            not usable, when event_types is not a list of known event types, when active is not a
            boolean, or when the normalised document does not satisfy the schema
    """
    params['name'] = _require_non_blank(params.get('name'), 'name')
    params['url'] = _validated_webhook_url(params.get('url'))
    params['event_types'] = _validated_event_types(params.get('event_types'))
    params['active'] = _validated_active(params.get('active'))

    _check_webhook_document_shape(params)


def _require_non_blank(value: Any, field_name: str) -> str:
    """
    Returns the value stripped, aborting when it is missing, blank or not text

    Args:
        value (Any): The raw parameter value
        field_name (str): Name of the parameter, used in the error message

    Raises:
        HTTPException: 400 when the value is None, is not a string, or contains only whitespace

    Returns:
        str: The value with surrounding whitespace removed
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        abort(400, WEBHOOK_FIELD_REQUIRED_MSG.format(field=field_name))

    if not isinstance(value, str):
        abort(400, WEBHOOK_TEXT_NOT_A_STRING_MSG.format(field=field_name, actual=value))

    return value.strip()


def _validated_webhook_url(value: Any) -> str:
    """
    Returns the target URL, aborting when it is missing, not a fetchable http(s) URL, or one whose host
    resolves to an address that is not public (``webhook_destination``)

    Args:
        value (Any): The raw ``url`` parameter

    Raises:
        HTTPException: 400 when the URL is missing, blank, carries a scheme outside
            ``WEBHOOK_ALLOWED_URL_SCHEMES``, has no host or an invalid port, or its host resolves to a
            non-public address

    Returns:
        str: The validated URL
    """
    url = _require_non_blank(value, 'url')

    # urlsplit never raises for a plain string, so the checks below are the whole guard
    parts = urlsplit(url)

    if parts.scheme.lower() not in WEBHOOK_ALLOWED_URL_SCHEMES:
        allowed = ', '.join(sorted(WEBHOOK_ALLOWED_URL_SCHEMES))
        abort(400, WEBHOOK_URL_SCHEME_MSG.format(allowed=allowed))

    if not parts.netloc:
        abort(400, WEBHOOK_URL_NO_HOST_MSG)

    refused: str | None = refused_destination_reason(url, configured_allowed_hosts())

    if refused:
        abort(400, WEBHOOK_URL_DESTINATION_MSG.format(reason=refused))

    return url


def _validated_event_types(value: Any) -> list[str]:
    """
    Reads ``event_types`` into a list of known WebhookEventType values

    A JSON body sends the list itself; a query string can only send its text spelling (a Python or
    JSON list literal), which is parsed with ``literal_eval``

    Args:
        value (Any): The raw ``event_types`` parameter - a list, or a list literal as a string

    Raises:
        HTTPException: 400 when the value is missing, is not a valid literal, is not a list, is empty
            or names an event type that does not exist

    Returns:
        list[str]: The event type values the webhook subscribes to
    """
    if value is None:
        abort(400, WEBHOOK_EVENT_TYPES_INVALID_MSG)

    event_types: Any = value

    if isinstance(value, str):
        try:
            event_types = literal_eval(value)
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            abort(400, WEBHOOK_EVENT_TYPES_INVALID_MSG)

    if not isinstance(event_types, list) or not event_types:
        abort(400, WEBHOOK_EVENT_TYPES_NOT_A_LIST_MSG)

    known = {event_type.value for event_type in WebhookEventType}
    unknown = [str(event_type) for event_type in event_types
               if not isinstance(event_type, str) or event_type not in known]

    if unknown:
        abort(400, WEBHOOK_EVENT_TYPES_UNKNOWN_MSG.format(unknown=', '.join(unknown),
                                                          allowed=', '.join(sorted(known))))

    return list(event_types)


def _validated_active(value: Any) -> bool:
    """
    Reads the ``active`` flag strictly, defaulting it when the write leaves it out

    A JSON body sends a bool, a query string the text 'true' / 'false'. Anything else is refused: read
    leniently, a ``1`` or a ``yes`` used to become False and store a webhook that never delivers

    Args:
        value (Any): The raw ``active`` parameter

    Raises:
        HTTPException: 400 when the value is neither a bool nor the text 'true' / 'false'

    Returns:
        bool: The flag, ``WEBHOOK_ACTIVE_DEFAULT`` when the value is absent
    """
    if value is None:
        return WEBHOOK_ACTIVE_DEFAULT

    try:
        return str_to_bool(value)
    except ValueError:
        abort(400, WEBHOOK_ACTIVE_INVALID_MSG.format(actual=value))


def _check_webhook_document_shape(params: dict[str, Any]) -> None:
    """
    Holds the normalised webhook document against the write schema

    Only the keys the schema declares are checked - a merged payload may carry others (the update
    route's pinned public_id, a stray query parameter), and ``CmdbWebhook.from_data`` reads the declared
    keys alone, so nothing else is stored

    Args:
        params (dict[str, Any]): The normalised payload

    Raises:
        HTTPException: 400 naming each field that does not satisfy the schema
    """
    document: dict[str, Any] = {key: params[key] for key in WEBHOOK_WRITE_SCHEMA if key in params}
    validator = Validator(WEBHOOK_WRITE_SCHEMA)

    if not validator.validate(document):
        abort(400, describe_schema_errors(validator.errors))

# -------------------------------------------------- EVENT EMISSION -------------------------------------------------- #

def build_webhook_payload(
        operation: WebhookEventType,
        object_before: dict[str, Any] | None,
        object_after: dict[str, Any] | None,
        changes: dict[str, Any] | None) -> dict[str, Any]:
    """
    Builds the event payload sent to webhook endpoints and stored as a CmdbWebhookEvent.

    An icon's image is sent as ``[icon]`` (``object_icon_values.without_icon_data``) - before, after and in the changes

    Args:
        operation (WebhookEventType): The operation that triggered the event
        object_before (dict[str, Any] | None): Object state before the change
        object_after (dict[str, Any] | None): Object state after the change
        changes (dict[str, Any] | None): Summary of the changes

    Returns:
        dict[str, Any]: The event payload (without transport metadata)
    """
    return {
        'event_time': datetime.now(timezone.utc),
        'operation': operation,
        'object_before': without_icon_data(object_before),
        'object_after': without_icon_data(object_after),
        'changes': without_icon_data(changes),
    }


def deliver_webhook_event(webhook: Any, payload: dict[str, Any],
                          webhook_events_manager: WebhooksEventManager) -> None:
    """
    POSTs one payload to one CmdbWebhook and records the resulting CmdbWebhookEvent

    Guarded on its own so one unreachable target cannot affect any other webhook, and so a failed
    attempt is still logged: a transport failure is recorded with ``WEBHOOK_NO_RESPONSE_CODE`` and
    ``status`` False rather than not being recorded at all. Any 2xx counts as delivered.

    The destination is judged again first (``webhook_destination``): a host that now resolves to a non-public
    address is not sent to, and recorded like a transport failure. A redirect is never followed - a 3xx is
    recorded with its code as not delivered.

    Args:
        webhook (Any): The CmdbWebhook to notify (needs ``url`` and ``public_id``)
        payload (dict[str, Any]): The event payload; this function adds the transport metadata to it
        webhook_events_manager (WebhooksEventManager): Manager used to store the CmdbWebhookEvent
    """
    refused: str | None = refused_destination_reason(webhook.url, configured_allowed_hosts())

    try:
        if refused:
            # The host may have resolved differently when the webhook was saved: judged again, and not sent
            LOGGER.warning("[deliver_webhook_event] Webhook ID: %s not delivered: %s", webhook.public_id, refused)
            response_code = WEBHOOK_NO_RESPONSE_CODE
            delivered = False
        else:
            # A redirect is not followed: it would carry the request to a destination nobody judged
            response: requests.Response = requests.post(
                webhook.url,
                data=json.dumps(payload, default=default, ensure_ascii=False, indent=2),
                headers={'Content-Type': 'application/json'},
                timeout=WEBHOOK_REQUEST_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
            response_code = response.status_code
            delivered = WEBHOOK_DELIVERED_STATUS_MIN <= response_code < WEBHOOK_DELIVERED_STATUS_MAX
    except Exception as err:
        LOGGER.error("[deliver_webhook_event] Webhook ID: %s could not be reached: %s. Type: %s",
                     webhook.public_id, err, type(err).__name__)
        response_code = WEBHOOK_NO_RESPONSE_CODE
        delivered = False

    payload.update({
        'webhook_id': webhook.public_id,
        'response_code': response_code,
        'status': delivered,
    })

    try:
        webhook_events_manager.insert_item(payload)
    except Exception as err:
        LOGGER.error("[deliver_webhook_event] Could not record the event of Webhook ID: %s: %s. Type: %s",
                     webhook.public_id, err, type(err).__name__)


def dispatch_webhook_deliveries(webhooks: list[Any], payload: dict[str, Any],
                                webhook_events_manager: WebhooksEventManager) -> None:
    """
    Hands one delivery per CmdbWebhook to the shared pool so the caller's write is not blocked

    Each delivery gets its own copy of the payload, because ``deliver_webhook_event`` adds that
    webhook's transport metadata to the dict it is given.

    Args:
        webhooks (list[Any]): The CmdbWebhooks to notify
        payload (dict[str, Any]): The event payload shared by every delivery
        webhook_events_manager (WebhooksEventManager): Manager used to store the CmdbWebhookEvents
    """
    for webhook in webhooks:
        DISPATCH_EXECUTOR.submit(deliver_webhook_event, webhook, dict(payload), webhook_events_manager)


def read_subscribed_webhooks(request_user: CmdbUser, operation: WebhookEventType) -> list[CmdbWebhook]:
    """
    Reads the active CmdbWebhooks subscribed to an operation - once per operation per request

    Args:
        request_user (CmdbUser): The user whose request triggered the event (selects the tenant)
        operation (WebhookEventType): The operation of the write

    Returns:
        list[CmdbWebhook]: The subscribed active webhooks (the request's cached list - not to be changed)
    """
    cache: dict[str, Any] | None = request_cache(SUBSCRIBED_WEBHOOKS_CACHE_KEY)

    if cache is not None and operation in cache:
        return cache[operation]

    webhooks_manager: WebhooksManager = ManagerProvider.get_manager(ManagerType.WEBHOOKS, request_user)
    webhooks: list[CmdbWebhook] = webhooks_manager.get_subscribed_webhooks(operation)

    if cache is not None:
        cache[operation] = webhooks

    return webhooks


def read_event_type_document(request_user: CmdbUser, type_id: int | None) -> dict[str, Any] | None:
    """
    Reads the CmdbType an event is about - its public_id, once per type per request

    Args:
        request_user (CmdbUser): The user whose request triggered the event (selects the tenant)
        type_id (int | None): The object's type

    Returns:
        dict[str, Any] | None: The type's document (its ``public_id`` only), or None when there is no type to read (a
            missing type is remembered as None too)
    """
    if type_id is None:
        return None

    cache: dict[str, Any] | None = request_cache(EVENT_TYPE_CACHE_KEY)

    if cache is not None and type_id in cache:
        return cache[type_id]

    types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    found: list[dict[str, Any]] = types_manager.find(
        criteria={TypeSchemaKey.PUBLIC_ID.value: type_id}, projection=EVENT_TYPE_PROJECTION,
    )
    type_document: dict[str, Any] | None = found[0] if found else None

    if cache is not None:
        cache[type_id] = type_document

    return type_document


def read_webhook_owners(request_user: CmdbUser, webhooks: list[Any]) -> dict[int, CmdbUser]:
    """
    Reads the owners of the given webhooks - in one query, and each owner once per request

    Args:
        request_user (CmdbUser): The user whose request triggered the event (selects the tenant)
        webhooks (list[Any]): The webhooks

    Returns:
        dict[int, CmdbUser]: The owners that exist, by public_id
    """
    owner_ids: list[int] = sorted({
        owner_id for owner_id in (getattr(webhook, WebhookKey.OWNER_ID.value, None) for webhook in webhooks)
        if isinstance(owner_id, int)
    })

    if not owner_ids:
        return {}

    # Owner id -> the user, or None for an id no user carries; an id is asked of the database once per request
    cache: dict[int, CmdbUser | None] | None = request_cache(WEBHOOK_OWNERS_CACHE_KEY)

    if cache is None:
        cache = {}

    unread: list[int] = [owner_id for owner_id in owner_ids if owner_id not in cache]

    if unread:
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
        found: dict[int, CmdbUser] = users_manager.get_user_lookup(unread)
        cache.update({owner_id: found.get(owner_id) for owner_id in unread})

    return {owner_id: cache[owner_id] for owner_id in owner_ids if cache[owner_id] is not None}


def send_webhook_event(
        request_user: CmdbUser,
        operation: WebhookEventType,
        object_before: dict[str, Any] | None = None,
        object_after: dict[str, Any] | None = None,
        changes: dict[str, Any] | None = None) -> None:
    """
    Notifies every active CmdbWebhook subscribed to the operation and records the resulting events

    The webhooks are read here, on the request thread, because resolving the managers needs the
    request context; the HTTP calls are then dispatched off it. Every read is made once per request
    (``read_subscribed_webhooks`` per operation, ``read_webhook_owners`` per owner, ``read_event_type_document`` per
    type), so a bulk write that emits one event per object pays for the lookup once. Failures while reading are
    swallowed (logged) so a webhook problem never breaks the triggering object operation - a per-delivery
    failure is handled in ``deliver_webhook_event`` and does not reach this level. Only the webhooks whose
    owner may READ the object's type are notified (``webhook_delivery_scope``); a skipped one leaves no event.

    Args:
        request_user (CmdbUser): The user whose request triggered the event (used to resolve managers)
        operation (WebhookEventType): The operation that triggered the event
        object_before (dict[str, Any] | None): Object state before the change
        object_after (dict[str, Any] | None): Object state after the change
        changes (dict[str, Any] | None): Summary of the changes
    """
    try:
        # Only active webhooks subscribed to this operation - read once per request, however many objects it writes
        webhooks: list[Any] = read_subscribed_webhooks(request_user, operation)

        # Only to webhooks whose owner may read the object - the payload leaves the installation's ACL behind
        if webhooks:
            webhooks = scope_webhooks_to_owners(
                webhooks,
                read_event_type_document(request_user, event_type_id(object_before, object_after)),
                read_webhook_owners(request_user, webhooks),
                tuple(state for state in (object_before, object_after) if state),
            )

        if not webhooks:
            return

        webhook_events_manager: WebhooksEventManager = ManagerProvider.get_manager(
            ManagerType.WEBHOOKS_EVENT, request_user
        )

        # One payload for the whole fan-out - it is identical for every webhook
        payload = build_webhook_payload(operation, object_before, object_after, changes)

        dispatch_webhook_deliveries(webhooks, payload, webhook_events_manager)
    except Exception as err:
        LOGGER.error("[send_webhook_event] Exception: %s, Type: %s", str(err), type(err))
