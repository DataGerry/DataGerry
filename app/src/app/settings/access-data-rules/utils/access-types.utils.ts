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
/* ------------------------------------------------------------------------------------------------------------------ */

/** Type labels for the ids; a Type the caller cannot read keeps its id. */
export function describeTypes(typeIds: number[], labels: ReadonlyMap<number, string>): string {
    return typeIds.map(typeId => labels.get(typeId) ?? `Type ${typeId}`).join(', ');
}


export function restrictsTypesMessage(typeIds: number[], labels: ReadonlyMap<number, string>): string {
    return `These Types become visible only to groups with an assignment: ${describeTypes(typeIds, labels)}. `
        + 'Give your own group a role on them too.';
}


export function opensTypesMessage(typeIds: number[], labels: ReadonlyMap<number, string>): string {
    return typeIds.length
        ? `These Types open to every user group: ${describeTypes(typeIds, labels)}.`
        : 'Some Types open to every user group.';
}
