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

import { ACCESS_RIGHT_LABELS, ASSIGNMENT_EDIT_RIGHT } from '../models/access-rights.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** "User has not the required right <name>", alternatives joined by " or ". */
const MISSING_RIGHT_PATTERN = /required right ([\w.-]+(?: or [\w.-]+)*)/;
const RIGHT_ALTERNATIVES_SEPARATOR = ' or ';
/** A delegate's refusal names no right; editing assignments lifts the limit. */
const DELEGATION_LIMIT_FRAGMENT = 'delegate assignments only within it';

/** The backend's message, on a 403 followed by the right it misses in plain words; the fallback without one. */
export function accessErrorMessage(error: unknown, fallback: string): string {
    const message = error instanceof HttpErrorResponse && typeof error.error?.message === 'string'
        ? error.error.message.trim()
        : '';

    if (!message) {
        return fallback;
    }

    const hint = error instanceof HttpErrorResponse && error.status === 403 ? missingRightHint(message) : '';

    return hint ? `${withFullStop(message)} ${hint}` : message;
}


/** Names the missing right of a 403 message; empty when it names none or one without a label. */
export function missingRightHint(message: string): string {
    const rights = MISSING_RIGHT_PATTERN.exec(message)?.[1].split(RIGHT_ALTERNATIVES_SEPARATOR)
        ?? (message.includes(DELEGATION_LIMIT_FRAGMENT) ? [ASSIGNMENT_EDIT_RIGHT] : []);
    const labels = rights.map(right => ACCESS_RIGHT_LABELS[right]);

    return labels.length && labels.every(Boolean) ? `You also need ${labels.join(' or ')}.` : '';
}


function withFullStop(message: string): string {
    return /[.!?]$/.test(message) ? message : `${message}.`;
}
