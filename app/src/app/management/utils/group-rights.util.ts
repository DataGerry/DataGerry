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

* You should have received a copy of the GNU Affero General Public License
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Group } from '../models/group';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Whether the group holds a right the caller lacks; the backend refuses adding a non-admin's users to it. */
export function groupHoldsUnheldRight(group: Group, holdsRight: (name: string) => boolean): boolean {
    return (group.rights ?? [])
        .map(right => typeof right === 'string' ? right : right?.name)
        .some(name => typeof name === 'string' && !holdsRight(name));
}
