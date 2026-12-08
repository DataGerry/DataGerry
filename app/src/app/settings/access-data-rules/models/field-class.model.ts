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
import { FormControl, FormGroup } from '@angular/forms';

import { FieldSource } from './field-protection.model';
import { ScopeRole } from './scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export const FIELD_CLASS_NAME_PATTERN = /^[a-z][a-z0-9_-]{0,63}$/;
export const RESERVED_FIELD_CLASS_NAME = 'system';
export const FIELD_CLASS_LABEL_MAX_LENGTH = 255;

export interface FieldClass {
    public_id: number;
    /** Lowercase slug, fixed after create. */
    name: string;
    label: string;
    description: string;
}

export type FieldClassPayload = Omit<FieldClass, 'public_id'>;

/** A field carrying the class, named at its source. */
export interface FieldClassFieldRef {
    source: FieldSource;
    source_id: number;
    name: string;
}

export interface FieldClassUsage {
    scope_roles: ScopeRole[];
    fields: FieldClassFieldRef[];
}

export type FieldClassForm = FormGroup<{
    name: FormControl<string>;
    label: FormControl<string>;
    description: FormControl<string>;
    comment: FormControl<string>;
}>;
