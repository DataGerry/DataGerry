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
import { LocationTreeSearchNode } from '../services/location.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The tree search also answers each match's parents, so only nodes whose own name contains the term count. */
export function collectLocationIdsByName(nodes: LocationTreeSearchNode[], term: string): number[] {
    const needle = term.toLowerCase();
    const ids: number[] = [];
    const pending = [...(nodes ?? [])];

    while (pending.length > 0) {
        const node = pending.pop();

        if (typeof node?.name === 'string' && node.name.toLowerCase().includes(needle)) {
            ids.push(node.public_id);
        }

        pending.push(...(node?.children ?? []));
    }

    return ids;
}
