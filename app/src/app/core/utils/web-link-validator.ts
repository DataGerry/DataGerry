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

import { externalHrefProblem, linkValueProblem } from './web-link.util';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Refuses a link field value the server would refuse; the reason is in `webLink`. */
export function webLinkValidator(control: AbstractControl): ValidationErrors | null {
    const problem = linkValueProblem(control.value);

    return problem ? { webLink: problem } : null;
}


/** Refuses an external link href that can never be an http(s) address; the reason is in `externalHref`. */
export function externalHrefValidator(control: AbstractControl): ValidationErrors | null {
    if (!control.value) {
        return null;
    }

    const problem = externalHrefProblem(control.value);

    return problem ? { externalHref: problem } : null;
}
