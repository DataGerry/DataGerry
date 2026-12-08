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

import { APIInsertSingleResponse } from 'src/app/services/models/api-response';
import { FieldSource } from './field-protection.model';
import { ScopeRole } from './scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export const FIELD_CLASS_NAME_MAX_LENGTH = 255;

/** The backend's limit for the fields picked in one create. */
export const FIELD_CLASS_MAX_PICKED_FIELDS = 1000;

export interface FieldClass {
    public_id: number;
    /** Free text, unique regardless of case; cannot change after creation. */
    name: string;
    description: string;
}

/** A field carrying the class, named at its source. */
export interface FieldClassFieldRef {
    source: FieldSource;
    source_id: number;
    name: string;
}

export interface FieldClassPayload {
    name: string;
    description: string;
    /** Regular fields that get the class with the create; not accepted on update. */
    fields?: FieldClassFieldRef[];
}

export type FieldClassUpdate = Pick<FieldClassPayload, 'description'>;

export interface FieldClassCreateResponse extends APIInsertSingleResponse<FieldClass> {
    changed_fields: FieldClassFieldRef[];
}

/** A regular field the create dialog offers. */
export interface FieldClassFieldOption {
    /** `source:source_id:name`, unique per field. */
    key: string;
    label: string;
    /** Where the field is defined, and for a template the Types it reaches. */
    detail: string;
    ref: FieldClassFieldRef;
}

export interface FieldClassUsage {
    scope_roles: ScopeRole[];
    fields: FieldClassFieldRef[];
}

export type FieldClassForm = FormGroup<{
    name: FormControl<string>;
    description: FormControl<string>;
    fields: FormControl<string[]>;
    comment: FormControl<string>;
}>;
