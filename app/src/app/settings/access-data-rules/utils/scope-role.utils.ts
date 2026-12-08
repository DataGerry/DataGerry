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
import { ALL_TYPES, AllTypes, ScopeRole, ScopeRolePayload } from '../models/scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export function isAllTypes(types: number[] | AllTypes): types is AllTypes {
    return types === ALL_TYPES;
}



/** Create and edit write fields, so a role granting either must choose which. */
export function needsFieldChoice(operations: readonly AccessOperation[]): boolean {
    return operations.includes('create') || operations.includes('edit');
}


export function hasFieldChoice(writeRegularFields: boolean, fieldClasses: readonly string[]): boolean {
    return writeRegularFields || fieldClasses.length > 0;
}



/** Roles granting create or edit whose only field choice is this class; the backend refuses its delete. */
export function rolesBlockingClassDelete(className: string, scopeRoles: readonly ScopeRole[]): ScopeRole[] {
    return scopeRoles.filter(role => needsFieldChoice(role.operations)
        && !role.write_regular_fields
        && role.field_classes.length > 0
        && role.field_classes.every(name => name === className));
}


/** Keys of the payload that differ from the stored role; PUT keeps every key it does not receive. */
export function getScopeRoleChanges(stored: ScopeRole, payload: ScopeRolePayload): Partial<ScopeRolePayload> {
    const changes: Partial<ScopeRolePayload> = {};

    if (payload.name !== stored.name) {
        changes.name = payload.name;
    }

    if (payload.description !== stored.description) {
        changes.description = payload.description;
    }

    if (!isSameTypes(payload.types, stored.types)) {
        changes.types = payload.types;
    }

    if (!isSameSet(payload.operations, stored.operations)) {
        changes.operations = payload.operations;
    }

    if (payload.write_regular_fields !== stored.write_regular_fields) {
        changes.write_regular_fields = payload.write_regular_fields;
    }

    if (!isSameSet(payload.field_classes, stored.field_classes)) {
        changes.field_classes = payload.field_classes;
    }

    return changes;
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function isSameTypes(left: number[] | AllTypes, right: number[] | AllTypes): boolean {
    if (isAllTypes(left) || isAllTypes(right)) {
        return left === right;
    }

    return isSameSet(left, right);
}


function isSameSet<T>(left: readonly T[], right: readonly T[]): boolean {
    return left.length === right.length && left.every(value => right.includes(value));
}
