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
The write guards and lookups the port <-> interface link routes share

The split mirrors the connection routes: cmdb.framework.port.interface_links holds the pure resolution
and the dangling detection, and this module turns them into HTTP refusals.

The rule worth stating once: **creating an already-dangling link is refused, an existing link going
dangling is not.** The first is a mistake visible at the moment it is made; the second happens because
an MDS row id is not durable, and deleting the link automatically would destroy the only record of what
the customer meant
"""
from logging import Logger, getLogger
from typing import Any

from flask import abort

from cmdb.manager import ObjectsManager, TypesManager
from cmdb.manager.port_interface_links_manager import PortInterfaceLinksManager
from cmdb.manager.ports_manager import PortsManager
from cmdb.framework.ipam.reference_disclosure import HiddenObjects
from cmdb.framework.access_engine import admitted_object_ids
from cmdb.framework.person_selector.selector_labeller import person_labeller

from cmdb.models.port_interface_link_model import InterfaceRelationType, PortInterfaceLinkKey
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.special_type_model.ipam_constants import IpamSection
from cmdb.models.user_model import CmdbUser

from cmdb.models.access_model import AccessControlPermission, ScopeOperation

from cmdb.utils import coerce_whole_number

from cmdb.framework.port.assignable_interfaces import (
    build_assignable_interface_rows,
    build_subnet_lookup,
    referenced_subnet_ids,
)
from cmdb.framework.port.interface_links import find_interface_row, resolve_link_row

from cmdb.interface.rest_api.routes.port_routes.port_interface_link_constants import (
    INTERFACE_OBJECT_PROJECTION,
    INTERFACE_ROW_KEY,
    PORT_INTERFACE_LINKS_KEY,
    LINK_ALREADY_EXISTS_MESSAGE,
    LINK_FIELD_IMMUTABLE_MESSAGE,
    LINK_INTERFACE_OBJECT_NOT_FOUND_MESSAGE,
    LINK_FOREIGN_INTERFACE_MESSAGE,
    LINK_INTERFACE_ROW_NOT_FOUND_MESSAGE,
    LINK_MISSING_MULTI_DATA_ID_MESSAGE,
    LINK_NOT_FOUND_MESSAGE,
    LINK_PORT_NOT_FOUND_MESSAGE,
    LINK_RELATION_TYPE_INVALID_MESSAGE,
    InterfaceLinkRequestKey,
)
from cmdb.interface.rest_api.routes.port_routes.port_route_helper import (
    collect_port_ids,
    get_accessible_owner_or_abort,
)
from cmdb.models.port_model import PortKey
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The identity keys an update may not change, in the order they are reported
IMMUTABLE_REQUEST_KEYS: tuple[InterfaceLinkRequestKey, ...] = (
    InterfaceLinkRequestKey.INTERFACE_OBJECT_ID,
    InterfaceLinkRequestKey.INTERFACE_SECTION_ID,
    InterfaceLinkRequestKey.INTERFACE_MULTI_DATA_ID,
)

# -------------------------------------------------------------------------------------------------------------------- #
#                                                      lookups                                                         #
# -------------------------------------------------------------------------------------------------------------------- #

def get_link_or_abort(
        port_interface_links_manager: PortInterfaceLinksManager,
        public_id: int) -> dict[str, Any]:
    """
    Reads a CmdbPortInterfaceLink or aborts 404

    Args:
        port_interface_links_manager (PortInterfaceLinksManager): db interface for the links
        public_id (int): public_id of the CmdbPortInterfaceLink

    Raises:
        HTTPException: 404 when no link with that public_id exists

    Returns:
        dict[str, Any]: The stored link document
    """
    link: dict[str, Any] | None = port_interface_links_manager.get_item(public_id, as_dict=True)

    if not link:
        abort(404, LINK_NOT_FOUND_MESSAGE.format(public_id=public_id))

    return link


def get_accessible_port_or_abort(
        ports_manager: PortsManager,
        objects_manager: ObjectsManager,
        port_id: int,
        request_user: CmdbUser,
        permission: AccessControlPermission) -> dict[str, Any]:
    """
    Reads a CmdbPort through the caller's access to its OWNER object, or aborts

    The same check every /ports route performs, for the same reason: a link is an attribute of a port,
    so reading or writing one is reading or writing part of the port's owner object.

    The caller's access to the INTERFACE object is deliberately NOT checked, following the connection
    routes' rule for a row that spans two objects. That is recorded rather than hidden: a caller who may
    edit a port can link it to an interface on an object they cannot open, and a link read tells them
    that interface row exists

    Args:
        ports_manager (PortsManager): db interface for CmdbPorts
        objects_manager (ObjectsManager): db interface for CmdbObjects
        port_id (int): public_id of the CmdbPort
        request_user (CmdbUser): The user performing the request
        permission (AccessControlPermission): The permission required on the port's owner object

    Raises:
        AccessDeniedError: When the caller's access rules do not grant the permission on the owner object
        HTTPException: 404 when the port or its owner does not exist

    Returns:
        dict[str, Any]: The stored port document
    """
    port: dict[str, Any] | None = ports_manager.get_item(port_id, as_dict=True)

    if not port:
        abort(404, LINK_PORT_NOT_FOUND_MESSAGE.format(port_id=port_id))

    get_accessible_owner_or_abort(
        objects_manager, port.get(PortKey.OBJECT_ID.value), request_user, permission,
    )

    return port

# -------------------------------------------------------------------------------------------------------------------- #
#                                                    write guards                                                      #
# -------------------------------------------------------------------------------------------------------------------- #

def get_requested_relation_type_or_abort(payload: dict[str, Any]) -> str:
    """
    Reads the relation type from a request body, aborting 400 on a missing or unknown value

    The list is fixed and non-customizable by decision, so an unknown value is a typo rather than a
    list the customer still has to extend - which is why the message names the five allowed tokens

    Args:
        payload (dict[str, Any]): The request body

    Raises:
        HTTPException: 400 when the relation type is absent or not an InterfaceRelationType value

    Returns:
        str: The requested InterfaceRelationType value
    """
    raw: Any = payload.get(InterfaceLinkRequestKey.RELATION_TYPE.value)

    if not isinstance(raw, str) or not InterfaceRelationType.is_valid(raw):
        abort(400, LINK_RELATION_TYPE_INVALID_MESSAGE.format(
            relation_type=raw,
            allowed=', '.join(member.value for member in InterfaceRelationType),
        ))

    return raw


def get_requested_multi_data_id_or_abort(payload: dict[str, Any]) -> int:
    """
    Reads the MDS row id from a request body, aborting 400 when there is none

    The concept refuses linking an interface row that carries no multi_data_id outright: the id IS the
    reference, so a link without one would point at nothing from the moment it was created

    Args:
        payload (dict[str, Any]): The request body

    Raises:
        HTTPException: 400 when the row id is absent or not a whole number

    Returns:
        int: The requested multi_data_id
    """
    multi_data_id: int | None = coerce_whole_number(
        payload.get(InterfaceLinkRequestKey.INTERFACE_MULTI_DATA_ID.value),
    )

    if multi_data_id is None:
        abort(400, LINK_MISSING_MULTI_DATA_ID_MESSAGE)

    return multi_data_id


def get_interface_row_or_abort(
        objects_manager: ObjectsManager,
        object_id: Any,
        section_id: str,
        multi_data_id: int) -> dict[str, Any]:
    """
    Resolves the interface row a create names, aborting when it is not there

    Creating an already-dangling link is refused here. A link going dangling LATER is tolerated and
    reported instead - the difference is that this one is a mistake the write path can see

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        object_id (Any): public_id of the CmdbObject that should hold the row
        section_id (str): Name of the MDS section the row should live in
        multi_data_id (int): The row's multi_data_id

    Raises:
        HTTPException: 404 when the object does not exist, 400 when it holds no such row

    Returns:
        dict[str, Any]: The interface MDS row
    """
    if not isinstance(object_id, int):
        abort(404, LINK_INTERFACE_OBJECT_NOT_FOUND_MESSAGE.format(object_id=object_id))

    interface_object: dict[str, Any] | None = objects_manager.get_object(object_id)

    if not interface_object:
        abort(404, LINK_INTERFACE_OBJECT_NOT_FOUND_MESSAGE.format(object_id=object_id))

    row: dict[str, Any] | None = find_interface_row(interface_object, section_id, multi_data_id)

    if not row:
        abort(400, LINK_INTERFACE_ROW_NOT_FOUND_MESSAGE.format(
            object_id=object_id, section_id=section_id, multi_data_id=multi_data_id,
        ))

    return row


def enforce_link_is_new(
        port_interface_links_manager: PortInterfaceLinksManager,
        candidate: dict[str, Any]) -> None:
    """
    Aborts 400 when this port is already linked to this interface row

    A readable rejection for the ordinary case. It is not the guarantee - being a read followed by a
    write it cannot stop two concurrent requests, which is what the unique index on the identity tuple
    is for

    Args:
        port_interface_links_manager (PortInterfaceLinksManager): db interface for the links
        candidate (dict[str, Any]): The link document about to be written

    Raises:
        HTTPException: 400 when an identical link already exists
    """
    existing: dict[str, Any] | None = port_interface_links_manager.get_one_by({
        key.value: candidate[key.value] for key in (
            PortInterfaceLinkKey.PORT_ID,
            PortInterfaceLinkKey.INTERFACE_OBJECT_ID,
            PortInterfaceLinkKey.INTERFACE_SECTION_ID,
            PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID,
        )
    })

    if existing:
        abort(400, LINK_ALREADY_EXISTS_MESSAGE.format(
            port_id=candidate[PortInterfaceLinkKey.PORT_ID.value],
        ))


def refuse_identity_change(stored_link: dict[str, Any], payload: dict[str, Any]) -> None:
    """
    Aborts 400 when an update payload would change which interface row the link names

    The three interface keys are the link's identity, so changing one is creating a different link
    rather than editing this one. Only the relation type describes the pair, and it is what an update
    writes. A payload repeating the stored values is fine, since a client that round-trips a GET must
    not be punished for sending them back

    Args:
        stored_link (dict[str, Any]): The link as currently stored
        payload (dict[str, Any]): The request body

    Raises:
        HTTPException: 400 when an identity key differs from the stored value
    """
    for key in IMMUTABLE_REQUEST_KEYS:
        requested: Any = payload.get(key.value)

        if requested is not None and requested != stored_link.get(key.value):
            abort(400, LINK_FIELD_IMMUTABLE_MESSAGE.format(field=key.value))

# -------------------------------------------------------------------------------------------------------------------- #
#                                                building and resolving                                                #
# -------------------------------------------------------------------------------------------------------------------- #

def build_link_candidate(port_id: int, payload: dict[str, Any], multi_data_id: int,
                         relation_type: str) -> dict[str, Any]:
    """
    Builds the link document a create writes

    The section id defaults to the IPAM interface template, which is the only interface-bearing section
    today. It is STORED rather than assumed, so the triple stays self-describing and a second such
    section later would not invalidate every existing row

    Args:
        port_id (int): public_id of the CmdbPort, taken from the URL
        payload (dict[str, Any]): The request body
        multi_data_id (int): The already-validated MDS row id
        relation_type (str): The already-validated InterfaceRelationType value

    Returns:
        dict[str, Any]: The link document without its identity and audit fields
    """
    return {
        PortInterfaceLinkKey.PORT_ID.value: port_id,
        PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value: payload.get(
            InterfaceLinkRequestKey.INTERFACE_OBJECT_ID.value,
        ),
        PortInterfaceLinkKey.INTERFACE_SECTION_ID.value: payload.get(
            InterfaceLinkRequestKey.INTERFACE_SECTION_ID.value,
        ) or IpamSection.INTERFACE.value,
        PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID.value: multi_data_id,
        PortInterfaceLinkKey.RELATION_TYPE.value: relation_type,
    }


def enforce_interface_on_port_object(port: dict[str, Any], candidate: dict[str, Any]) -> None:
    """
    Refuses a link whose interface row lives on a CmdbObject other than the port's own

    **A port may only be linked to its own object's interfaces.** A port and the interface running on
    it are two descriptions of the same physical device, so an interface on another object belongs to
    that device's ports. The picker only ever offers the port's own object, but the picker is a
    convenience - this is the rule, and it is enforced where the write happens.

    The check is identity, not containment: the payload still carries ``interface_object_id`` (the
    picker hands the whole triple back under the create route's key names), and a body naming a
    different object is **refused rather than silently corrected**, exactly as a port update naming a
    different ``object_id`` is refused

    Args:
        port (dict[str, Any]): The CmdbPort the link is being created on
        candidate (dict[str, Any]): The link document being built

    Raises:
        HTTPException: 400 when the interface object is not the port's owner
    """
    owner_object_id: Any = port.get(PortKey.OBJECT_ID.value)
    interface_object_id: Any = candidate.get(PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value)

    if interface_object_id != owner_object_id:
        abort(400, LINK_FOREIGN_INTERFACE_MESSAGE.format(
            port_id=port.get(PortKey.PUBLIC_ID.value),
            owner_object_id=owner_object_id,
            interface_object_id=interface_object_id,
        ))


def with_interface_rows(
        objects_manager: ObjectsManager,
        links: list[dict[str, Any]],
        known_objects: dict[int, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """
    Adds each link's live interface row to a read response, where it still resolves

    **The objects are read once each, not once per link**: whether a row exists is a question about one
    CmdbObject, and a port with a bond and four VLAN sub-interfaces on the same peer would otherwise
    cost five identical reads.

    A dangling link comes back WITHOUT the row key rather than as an error or an omission from the
    list. The customer has to see that the link exists and that what it named is gone - that is the
    whole point of tolerating it

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        links (list[dict[str, Any]]): The link documents about to be returned
        known_objects (dict[int, dict[str, Any]] | None): CmdbObjects the caller has already read,
            keyed by public_id. A link pointing at one of them costs no read at all - which is the
            whole saving on the object-level port read, where every link points at the owner object
            the route loaded for the access check (an interface must live on the port's own object)

    Returns:
        list[dict[str, Any]]: The same link documents, each carrying its interface row when resolvable
    """
    resolved: dict[int, dict[str, Any]] = dict(known_objects or {})

    object_ids: set[Any] = {
        link.get(PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value) for link in links
    }
    interface_objects: dict[Any, Any] = {
        object_id: resolved[object_id] if object_id in resolved else objects_manager.get_object(object_id)
        for object_id in object_ids if isinstance(object_id, int)
    }

    for link in links:
        row: dict[str, Any] | None = resolve_link_row(
            link, interface_objects.get(link.get(PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value)),
        )

        if row is not None:
            link[INTERFACE_ROW_KEY] = row

    return links


def with_interface_links(
        port_interface_links_manager: PortInterfaceLinksManager,
        objects_manager: ObjectsManager,
        ports: list[dict[str, Any]],
        owner_object: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    Adds each port's interface links, with their resolved rows, to a port read response

    The ports panel shows a port's addresses next to the port, so both port reads answer with the
    links already attached rather than making the client fetch
    ``GET /ports/<id>/interface_links/`` per row - 48 follow-up requests for a switch.

    **One batched query for the whole page**, the same shape the connected flag uses: the links of
    every port on the page come back in a single indexed `$in`. Resolving their rows normally costs
    nothing on top, because an interface has to live on the port's OWN object and the caller passes
    that object in - it was already read for the access check.

    A port with no links carries an empty list, never a missing key: "this port is linked to nothing"
    is the common state and the client should not have to tell it apart from "the server did not
    answer that question". A DANGLING link is listed too, without its row - the same contract the
    dedicated link routes have

    Args:
        port_interface_links_manager (PortInterfaceLinksManager): db interface for the links
        objects_manager (ObjectsManager): db interface for CmdbObjects, used only for a row whose
            object the caller did not already read
        ports (list[dict[str, Any]]): The port documents about to be returned, modified in place
        owner_object (dict[str, Any] | None): The ports' owner CmdbObject when the caller already has
            it, so its rows resolve without a second read

    Returns:
        list[dict[str, Any]]: The same port documents, each carrying its interface links
    """
    port_ids: list[int] = collect_port_ids(ports)

    links: list[dict[str, Any]] = port_interface_links_manager.get_links_of_ports(port_ids)

    known_objects: dict[int, dict[str, Any]] = {}
    owner_object_id: Any = (owner_object or {}).get(CmdbObjectKey.PUBLIC_ID.value)

    if owner_object and isinstance(owner_object_id, int):
        known_objects[owner_object_id] = owner_object

    with_interface_rows(objects_manager, links, known_objects)

    links_by_port: dict[Any, list[dict[str, Any]]] = {}

    for link in links:
        links_by_port.setdefault(link.get(PortInterfaceLinkKey.PORT_ID.value), []).append(link)

    for port in ports:
        port[PORT_INTERFACE_LINKS_KEY] = links_by_port.get(port.get(PortKey.PUBLIC_ID.value), [])

    return ports


def read_interface_objects(
        objects_manager: ObjectsManager,
        links: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """
    Reads every CmdbObject the given links point at - all of them in one query, each only as much as a row lookup reads

    Backs the dangling-link report, which judges each link against the object holding its row: one ``$in`` over the
    indexed ``public_id``, projected to the id, the Type and the multi-data sections (``INTERFACE_OBJECT_PROJECTION``),
    whatever the number of linked devices. Objects that no longer exist are simply absent from the mapping, which the
    report reads as 'gone'

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        links (list[dict[str, Any]]): The link documents to resolve the objects of

    Returns:
        dict[int, dict[str, Any]]: The CmdbObjects keyed by public_id, missing ones omitted
    """
    object_ids: set[int] = {
        link[PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value] for link in links
        if isinstance(link.get(PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value), int)
    }

    if not object_ids:
        return {}

    found: list[dict[str, Any]] = objects_manager.find_objects(
        {CmdbObjectKey.PUBLIC_ID.value: {'$in': sorted(object_ids)}}, as_dict=True,
        projection=INTERFACE_OBJECT_PROJECTION,
    )

    return {document[CmdbObjectKey.PUBLIC_ID.value]: document for document in found
            if isinstance(document.get(CmdbObjectKey.PUBLIC_ID.value), int)}


def drop_links_of_hidden_objects(
        links: list[dict[str, Any]],
        interface_objects: dict[int, dict[str, Any]],
        request_user: CmdbUser) -> list[dict[str, Any]]:
    """
    Keeps the links whose CmdbObject the caller may view - the list counterpart of a single link read

    A link's interface object is its port's owner (a port may only link its own object's interfaces), so judging
    that object is the owner check every other link read performs. The objects are judged per object, together, in
    one read (``admitted_object_ids``), so a conditional assignment admits the objects its condition matches. A link
    whose object is gone is kept: no object is left whose access could be judged, and an orphaned link is what the
    dangling report exists to show

    Args:
        links (list[dict[str, Any]]): The links to judge, each carrying at least its interface_object_id
        interface_objects (dict[int, dict[str, Any]]): The existing CmdbObjects the links name, keyed by public_id
        request_user (CmdbUser): The caller

    Raises:
        BaseManagerGetError: When the caller's access rules or the objects could not be read

    Returns:
        list[dict[str, Any]]: The links the caller may see, in the order given
    """
    object_key: str = PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value
    existing_ids: set[int] = {
        link[object_key] for link in links if link.get(object_key) in interface_objects
    }
    admitted: frozenset[int] = admitted_object_ids(request_user, ScopeOperation.VIEW, existing_ids)

    return [
        link for link in links
        if link.get(object_key) not in interface_objects or link.get(object_key) in admitted
    ]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                the picker's reads                                                    #
# -------------------------------------------------------------------------------------------------------------------- #

def read_assignable_candidate_objects(
        objects_manager: ObjectsManager,
        owner_object_id: Any) -> list[dict[str, Any]]:
    """
    Reads the CmdbObject whose interface rows the picker may offer

    **Exactly one document: the port's own object.** A port may only be linked to its own object's
    interfaces, so there is no scope to widen and no candidate set to filter - the caller already
    passed the access check on that object to reach this route at all, and an object with no interface rows simply
    contributes none.

    It still returns a LIST because the row builder shapes rows per object and orders by
    ``(object public_id, multi_data_id)``; one object is a list of one rather than a special case

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        owner_object_id (Any): public_id of the CmdbObject owning the port

    Returns:
        list[dict[str, Any]]: The owner document, or an empty list when it cannot be read
    """
    owner: dict[str, Any] | None = objects_manager.get_object(owner_object_id, as_dict=True)

    return [owner] if owner else []


def read_assignable_lookups(
        objects_manager: ObjectsManager,
        types_manager: TypesManager,
        candidate_objects: list[dict[str, Any]],
        hidden_types: HiddenObjects) -> tuple[dict[int, str], dict[int, str]]:
    """
    Bulk-resolves the type labels and summary lines the picker rows display

    Two queries for the whole page whatever the row count: the documents are already in hand, so the
    summary lines are composed from them rather than read back one object at a time

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        candidate_objects (list[dict[str, Any]]): The candidate CmdbObject documents
        hidden_types (HiddenObjects): The objects the caller may not see - a hidden person is left out of the lines

    Returns:
        tuple[dict[int, str], dict[int, str]]: ({type_id: label}, {object public_id: summary line})
    """
    if not candidate_objects:
        return {}, {}

    type_ids: list[int] = list({
        object_doc[CmdbObjectKey.TYPE_ID.value] for object_doc in candidate_objects
        if object_doc.get(CmdbObjectKey.TYPE_ID.value) is not None
    })
    object_ids: list[int] = [
        object_doc[CmdbObjectKey.PUBLIC_ID.value] for object_doc in candidate_objects
        if object_doc.get(CmdbObjectKey.PUBLIC_ID.value) is not None
    ]

    type_labels: dict[int, str] = {
        type_id: cmdb_type.label for type_id, cmdb_type in types_manager.get_types_lookup(type_ids).items()
    }
    summary_lines: dict[int, str] = objects_manager.get_summary_lines_lookup(
        object_ids, object_docs=candidate_objects,
        labeller=person_labeller(objects_manager, types_manager, hidden_types),
    )

    return type_labels, summary_lines


def read_visible_subnet_names(
        objects_manager: ObjectsManager,
        candidate_objects: list[dict[str, Any]],
        hidden_types: HiddenObjects) -> dict[int, str]:
    """
    Reads the names of the SUBNETs the candidate rows reference - only those the caller may see, so a hidden subnet
    is answered as no subnet and its name can neither be read nor matched by the picker's search

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        candidate_objects (list[dict[str, Any]]): The objects whose interface rows are offered
        hidden_types (HiddenObjects): The objects the caller may not see

    Raises:
        BaseManagerGetError: When the grants, a condition's references or the subnets could not be read

    Returns:
        dict[int, str]: {subnet public_id: name} of every visible referenced subnet that carries a name
    """
    subnet_ids: list[int] = referenced_subnet_ids(candidate_objects)

    if not subnet_ids:
        return {}

    criteria: dict[str, Any] = {CmdbObjectKey.PUBLIC_ID.value: {'$in': subnet_ids}}
    visible_criteria: dict[str, Any] = hidden_types.object_criteria()

    if visible_criteria:
        criteria = {'$and': [criteria, visible_criteria]}

    return build_subnet_lookup(objects_manager.find_objects(criteria, as_dict=True))


def read_assignable_interface_rows(
        objects_manager: ObjectsManager,
        types_manager: TypesManager,
        port_interface_links_manager: PortInterfaceLinksManager,
        port: dict[str, Any],
        hidden_types: HiddenObjects) -> list[dict[str, Any]]:
    """
    Reads and shapes every interface row the picker may offer for one CmdbPort

    The whole read side of the picker in one place, so the route stays a route: the candidate objects,
    the port's own links (the exclusion), the label / summary-line lookups and the subnet names. Four
    queries at most for the entire page, none of them per row

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        port_interface_links_manager (PortInterfaceLinksManager): db interface for the links
        port (dict[str, Any]): The CmdbPort the interface would be linked to
        hidden_types (HiddenObjects): The objects the caller may not see (``read_assignable_lookups``)

    Returns:
        list[dict[str, Any]]: The offerable rows, shaped and ordered, before search and pagination
    """
    candidate_objects: list[dict[str, Any]] = read_assignable_candidate_objects(
        objects_manager, port.get(PortKey.OBJECT_ID.value),
    )

    linked_rows: set[tuple[Any, Any]] = {
        (link.get(PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value),
         link.get(PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID.value))
        for link in port_interface_links_manager.get_links_of_port(port.get(PortKey.PUBLIC_ID.value))
    }

    type_labels, summary_lines = read_assignable_lookups(
        objects_manager, types_manager, candidate_objects, hidden_types,
    )
    subnet_names: dict[int, str] = read_visible_subnet_names(objects_manager, candidate_objects, hidden_types)

    return build_assignable_interface_rows(
        candidate_objects, linked_rows, type_labels, summary_lines, subnet_names,
    )
