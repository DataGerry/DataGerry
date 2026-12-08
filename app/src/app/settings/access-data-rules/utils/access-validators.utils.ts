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
import { AbstractControl, ValidationErrors } from '@angular/forms';

import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { SYSTEM_FIELD_CLASS } from 'src/app/core/models/field-access.model';
import { hasFieldChoice, needsFieldChoice } from './scope-role.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

export function notBlankValidator(control: AbstractControl): ValidationErrors | null {
    return typeof control.value === 'string' && control.value.length > 0 && !control.value.trim()
        ? { blank: true }
        : null;
}



/** The backend refuses a name with spaces at either end, not trimming it, and `system` in any casing. */
export function fieldClassNameValidator(control: AbstractControl): ValidationErrors | null {
    const value: unknown = control.value;

    if (typeof value !== 'string' || !value.trim()) {
        return null;
    }

    if (value !== value.trim()) {
        return { edgeWhitespace: true };
    }

    return value.toLowerCase() === SYSTEM_FIELD_CLASS ? { reservedName: true } : null;
}


/** A scope role granting create or edit must write regular fields, at least one field class, or both. */
export function fieldAccessRequiredValidator(group: AbstractControl): ValidationErrors | null {
    const operations: AccessOperation[] = group.get('operations')?.value ?? [];
    const writeRegularFields = group.get('write_regular_fields')?.value === true;
    const fieldClasses: string[] = group.get('field_classes')?.value ?? [];

    return !needsFieldChoice(operations) || hasFieldChoice(writeRegularFields, fieldClasses)
        ? null
        : { fieldAccessRequired: true };
}
