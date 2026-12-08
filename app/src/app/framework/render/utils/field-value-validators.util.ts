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
import { AbstractControl, ValidatorFn, Validators } from '@angular/forms';

import { webLinkValidator } from 'src/app/core/utils/web-link-validator';
import { ICON_FIELD_KIND } from 'src/app/core/utils/icon-value.util';
import { FieldValueRuleSource } from '../../models/field-value-rules';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Length caps the server applies per field kind; a link's is part of the link check. */
const MAX_LENGTH_BY_KIND: Readonly<Record<string, number>> = {
    text: 255,
    textarea: 65536
};


/** The server's checks on a field value; a value an edit keeps as stored passes all but the required check. */
export function fieldValueValidators(field: FieldValueRuleSource, storedValue?: unknown): ValidatorFn[] {
    const valueRules: ValidatorFn[] = [];
    const maxLength = MAX_LENGTH_BY_KIND[field?.type];

    if (maxLength) {
        valueRules.push(Validators.maxLength(maxLength));
    }

    if (field?.type === 'link') {
        valueRules.push(webLinkValidator);
    }

    // The server ignores a pattern on image data.
    if (field?.regex && field.type !== ICON_FIELD_KIND) {
        valueRules.push(Validators.pattern(field.regex));
    }

    const keepsStored = storedValue !== undefined && storedValue !== null && storedValue !== '';
    const validators = keepsStored
        ? valueRules.map(rule => (control: AbstractControl) => control.value === storedValue ? null : rule(control))
        : valueRules;

    return field?.required ? [Validators.required, ...validators] : validators;
}
