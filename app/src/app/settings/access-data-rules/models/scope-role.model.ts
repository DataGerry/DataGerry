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
import { Assignment } from './assignment.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Covers every Type, including Types created later. */
export const ALL_TYPES = '*';

export type AllTypes = typeof ALL_TYPES;

export interface ScopeRole {
    public_id: number;
    name: string;
    description: string;
    types: number[] | AllTypes;
    operations: AccessOperation[];
    /** Whether the role may write fields that carry no field class. */
    write_regular_fields: boolean;
    /** Field class names. */
    field_classes: string[];
}

export type ScopeRolePayload = Omit<ScopeRole, 'public_id'>;

export interface ScopeRoleUsage {
    assignments: Assignment[];
}
