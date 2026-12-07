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
import { AbstractControl, ValidationErrors, ValidatorFn } from '@angular/forms';
/* ------------------------------------------------------------------------------------------------------------------ */

export function reservedValueValidator(reserved: string): ValidatorFn {
    return (control: AbstractControl): ValidationErrors | null =>
        control.value === reserved ? { reserved: true } : null;
}


export function notBlankValidator(control: AbstractControl): ValidationErrors | null {
    return typeof control.value === 'string' && control.value.length > 0 && !control.value.trim()
        ? { blank: true }
        : null;
}


/** A scope role must write regular fields, at least one field class, or both. */
export function fieldAccessRequiredValidator(group: AbstractControl): ValidationErrors | null {
    const writeRegularFields = group.get('write_regular_fields')?.value === true;
    const fieldClasses: unknown = group.get('field_classes')?.value;
    const hasFieldClass = Array.isArray(fieldClasses) && fieldClasses.length > 0;

    return writeRegularFields || hasFieldClass ? null : { fieldAccessRequired: true };
}
