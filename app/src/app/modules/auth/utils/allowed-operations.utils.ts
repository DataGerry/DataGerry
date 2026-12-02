/*
* DATAGERRY - OpenSource Enterprise CMDB
* Copyright (C) 2026 becon GmbH
*
* This program is free software: you can redistribute it and/or modify
* it under the terms of the GNU Affero General Public License as
* published by the Free Software Foundation, either version 3 of the
* License, or (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU Affero General Public License for more details.
*
* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { AccessOperation } from 'src/app/core/models/access-operation.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Null when the answer carries no allowed operations, so the global rights decide alone. */
export function isOperationAllowed(
    allowed: readonly AccessOperation[] | null | undefined,
    required: AccessOperation | readonly AccessOperation[]
): boolean | null {
    if (!allowed) {
        return null;
    }

    const operations: readonly AccessOperation[] = typeof required === 'string' ? [required] : required;

    return operations.every(operation => allowed.includes(operation));
}
