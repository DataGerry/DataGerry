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
CSV (.csv) exports for the IPAM overviews

Two single-table exports live here:
- ``build_supernet_subnets_csv`` lists every subnet referencing a supernet, one row each, with the
  columns CIDR, IP range (first - last), used IPs and free IPs. An IPv4 supernet's table also carries
  a trailing 'Usage (%)' column; an IPv6 supernet omits it, since a used/total ratio against a 2**n
  address space is meaningless.
- ``build_subnet_ips_csv`` lists a subnet's IP-table rows, one row each, with the columns IP, type,
  status, assigned-to summary and MAC. An IPv4 subnet exports all assignable addresses (free +
  assigned); an IPv6 subnet exports only its assigned addresses.

Both pull their rows from the same overview pipelines that power the UI, so the exported figures
match what the user sees.

**Only the subnet IP export has a row limit** (``IpamSubnetIpsExport.MAX_EXPORT_ROWS``), and the
difference is deliberate. An IP export GENERATES its rows from one CIDR - a single IPv4 /8 subnet
would be 16M free-address rows - so the limit guards against an address space, not against data.
A supernet export writes one row per SUBNET document that exists and that the caller may read: the
supernet overview already loads every one of those documents on each request, so the export is
bounded by the stored data like that view, and every subnet is written out however many there are.
"""
import csv
from logging import Logger, getLogger
from typing import Any
from io import StringIO

from cmdb.manager import ObjectsManager, TypesManager
from cmdb.models.user_model import CmdbUser

from cmdb.models.special_type_model.ipam_constants import (
    IpamOverviewKey,
    IpamExport,
    IpamSubnetIpsExport,
    IpamRowStatus,
    IpAddressFamily,
)
from cmdb.framework.ipam.read_scope import IpamReadScope, resolve_read_scope
from cmdb.framework.ipam.supernet_overview import load_subnet_usage_rows, load_supernet_object, supernet_family
from cmdb.framework.ipam.subnet_overview import build_subnet_ip_export_rows
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# Encoding of the produced CSV bytes
CSV_ENCODING: str = 'utf-8'

# -------------------------------------------------------------------------------------------------------------------- #

def _to_csv_bytes(header: list[Any], rows: list[list[Any]]) -> bytes:
    """
    Serializes a header row plus data rows to CSV and returns the UTF-8 encoded bytes

    Uses the Excel CSV dialect (comma separator, CRLF line endings) so the output opens cleanly in
    spreadsheet tools; ``None`` cells are written as empty fields by ``csv.writer``

    Args:
        header (list[Any]): The ordered column header row
        rows (list[list[Any]]): The data rows, each a list of cell values in header order

    Returns:
        bytes: The serialized CSV document
    """
    buffer: StringIO = StringIO()
    writer = csv.writer(buffer, dialect=csv.excel)
    writer.writerow(header)
    writer.writerows(rows)

    return buffer.getvalue().encode(CSV_ENCODING)


def _format_ip_range(ip_range: dict[str, str] | None) -> str:
    """
    Renders a subnet's ip_range as 'first - last'

    Args:
        ip_range (dict[str, str] | None): The {first, last} range, or None for an unparsable CIDR

    Returns:
        str: 'first - last', or '' when no range is available
    """
    if not ip_range:
        return ''

    return f"{ip_range[IpamOverviewKey.FIRST]}{IpamExport.IP_RANGE_SEPARATOR}{ip_range[IpamOverviewKey.LAST]}"


def _subnet_export_row(row: dict[str, Any], include_usage: bool) -> list[Any]:
    """
    Maps one overview subnet row to its export cell values, matching the chosen header set

    Args:
        row (dict[str, Any]): A subnet overview row (see compute_subnet_row)
        include_usage (bool): Whether to append the IPv4-only usage-percent cell

    Returns:
        list[Any]: [cidr, ip_range, used_ips, free_ips] (+ usage_percent when include_usage)
    """
    cells: list[Any] = [
        row.get(IpamOverviewKey.CIDR),
        _format_ip_range(row.get(IpamOverviewKey.IP_RANGE)),
        row.get(IpamOverviewKey.USED_IPS),
        row.get(IpamOverviewKey.FREE_IPS),
    ]

    if include_usage:
        cells.append(row.get(IpamOverviewKey.USAGE_PERCENT))

    return cells


def build_supernet_subnets_csv(
    objects_manager: ObjectsManager,
    types_manager: TypesManager,
    supernet_public_id: int,
    request_user: CmdbUser | None = None,
) -> bytes:
    """
    Builds a CSV document listing all assigned subnets of a supernet and returns its bytes

    The supernet is read once: ``load_supernet_object`` validates it (exists / is a SUPERNET) and
    its family decides the column set - an IPv4 table carries the trailing 'Usage (%)' column, an
    IPv6 table omits it. The rows are the overview's usage rows (``load_subnet_usage_rows``) in
    ascending CIDR order, without the VLANs the overview shows, since the file has no VLAN column.
    There is no row limit: every subnet the caller may read is written (see the module docstring)

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        supernet_public_id (int): public_id of the SUPERNET whose subnets are exported
        request_user (CmdbUser | None): The caller; subnets of CmdbTypes it may not read are left out,
            and a supernet it may not read is not found. None reads without an access scope

    Raises:
        HTTPException: 404 when the supernet does not exist (or is not readable), 400 when the
            public_id is not a SUPERNET or no SUPERNET CmdbType is defined

    Returns:
        bytes: The serialized .csv document
    """
    read_scope: IpamReadScope = resolve_read_scope(request_user)

    supernet_obj: dict[str, Any] = load_supernet_object(
        objects_manager, types_manager, supernet_public_id, read_scope,
    )
    is_ipv6: bool = supernet_family(supernet_obj) == IpAddressFamily.IPV6

    rows: list[dict[str, Any]] = load_subnet_usage_rows(
        objects_manager, types_manager, supernet_public_id, read_scope,
    )

    # IPv4 tables carry the trailing 'Usage (%)' column; IPv6 tables omit it
    headers: list[str] = IpamExport.HEADERS if is_ipv6 else IpamExport.HEADERS + [IpamExport.USAGE_HEADER]
    data_rows: list[list[Any]] = [_subnet_export_row(row, include_usage=not is_ipv6) for row in rows]

    return _to_csv_bytes(headers, data_rows)


def _subnet_ip_export_row(row: dict[str, Any]) -> list[Any]:
    """
    Maps one overview IP row to its export cell values, matching IpamSubnetIpsExport.HEADERS

    The type and assigned-to columns carry the human-readable label / summary line (the same text
    the UI shows); a free row leaves type, assigned-to and MAC blank. The status enum is written as
    its plain value ('assigned' / 'free').

    Args:
        row (dict[str, Any]): An IP-table row (assigned / free shape as produced by _compose_ip_row)

    Returns:
        list[Any]: [ip, type_label, status, assigned_to_summary, mac]
    """
    type_info: dict[str, Any] | None = row.get(IpamOverviewKey.TYPE_INFO)
    assigned_to: dict[str, Any] | None = row.get(IpamOverviewKey.ASSIGNED_TO)
    status: Any = row.get(IpamOverviewKey.STATUS)

    return [
        row.get(IpamOverviewKey.IP),
        type_info.get(IpamOverviewKey.LABEL) if type_info else '',
        status.value if isinstance(status, IpamRowStatus) else status,
        assigned_to.get(IpamOverviewKey.SUMMARY_LINE) if assigned_to else '',
        row.get(IpamOverviewKey.MAC_ADDRESS) or '',
    ]


def build_subnet_ips_csv(
    objects_manager: ObjectsManager,
    types_manager: TypesManager,
    subnet_public_id: int,
    request_user: CmdbUser | None = None,
) -> bytes:
    """
    Builds a CSV document listing a subnet's IP rows and returns its bytes

    Validation of the subnet (exists / is a SUBNET / has a parsable range) and the oversized-export
    guard (IpamSubnetIpsExport.MAX_EXPORT_ROWS) are delegated to ``build_subnet_ip_export_rows``,
    which aborts before this function builds any document. IPv4 subnets export all assignable
    addresses (free + assigned); IPv6 subnets export only the assigned ones. The column set is the
    same for both families.

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        subnet_public_id (int): public_id of the SUBNET whose IPs are exported

    Returns:
        bytes: The serialized .csv document

    Raises:
        HTTPException: 404 / 400 propagated from ``build_subnet_ip_export_rows`` (bad id,
            unparsable range, or an export exceeding the row limit)
    """
    rows: list[dict[str, Any]] = build_subnet_ip_export_rows(
        objects_manager, types_manager, subnet_public_id, resolve_read_scope(request_user),
    )
    data_rows: list[list[Any]] = [_subnet_ip_export_row(row) for row in rows]

    return _to_csv_bytes(IpamSubnetIpsExport.HEADERS, data_rows)
