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
import { HttpErrorResponse } from '@angular/common/http';
import { AbstractControl } from '@angular/forms';
/* ------------------------------------------------------------------------------------------------------------------ */

const OUTSIDE_ACCESS_HINT = 'The object would end up outside your access - check the values or the location you set.';
/** A refused field write has its own message; the hint is about the object's new state. */
const FIELDS_REFUSED_PATTERN = /write the fields/;
const REFUSED_VALUE_PATTERN = /^Value of field '([^']+)'/;


/** The 403 of an object write changing a field the user may not write. */
export function isFieldRefusedError(error: unknown): boolean {
    return error instanceof HttpErrorResponse
        && error.status === 403
        && FIELDS_REFUSED_PATTERN.test(String(error.error?.message ?? ''));
}


/** The 403 of an object write whose new state leaves the user's scope. */
export function isOutsideAccessError(error: unknown): boolean {
    return error instanceof HttpErrorResponse
        && error.status === 403
        && !FIELDS_REFUSED_PATTERN.test(String(error.error?.message ?? ''));
}


/** The backend message of a failed object write, with a hint when the object would leave the user's access. */
export function objectWriteErrorMessage(error: unknown, fallback: string): string {
    const message = error instanceof HttpErrorResponse && typeof error.error?.message === 'string'
        ? error.error.message
        : '';

    if (isOutsideAccessError(error)) {
        return message ? `${message} ${OUTSIDE_ACCESS_HINT}` : OUTSIDE_ACCESS_HINT;
    }

    return message || fallback;
}


/** The 400 messages of an object write that refused field values, by field name; several are joined by ' | '. */
export function refusedValueMessages(error: unknown): Map<string, string> {
    const refused = new Map<string, string>();

    if (!(error instanceof HttpErrorResponse) || error.status !== 400 || typeof error.error?.message !== 'string') {
        return refused;
    }

    for (const message of error.error.message.split(' | ')) {
        const fieldName = REFUSED_VALUE_PATTERN.exec(message.trim())?.[1];

        if (fieldName && !refused.has(fieldName)) {
            refused.set(fieldName, message.trim());
        }
    }

    return refused;
}


/** Puts each refused value's message on its field; true when the write refused field values. */
export function markRefusedValues(form: AbstractControl | null | undefined, error: unknown): boolean {
    const refused = refusedValueMessages(error);

    refused.forEach((message, fieldName) => {
        const control = form?.get(fieldName);

        control?.setErrors({ ...control.errors, backendValidation: { message } });
        control?.markAsTouched();
    });

    return refused.size > 0;
}
