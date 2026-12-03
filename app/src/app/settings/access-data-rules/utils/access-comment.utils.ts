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
import { FormControl, Validators } from '@angular/forms';

import { ACCESS_COMMENT_MAX_LENGTH } from '../models/access-limits.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export const ACCESS_COMMENT_HINT = 'Optional. Why you make this change; kept in the change history.';

/** A comment is recorded only with a change. */
export const COMMENT_WITHOUT_CHANGE_MESSAGE =
    'Nothing changed, so the comment cannot be saved. Make a change or clear the comment.';


export function createCommentControl(): FormControl<string> {
    return new FormControl('', { nonNullable: true, validators: [Validators.maxLength(ACCESS_COMMENT_MAX_LENGTH)] });
}


export function commentError(control: FormControl<string>): string {
    return control.touched && control.hasError('maxlength')
        ? `Use at most ${ACCESS_COMMENT_MAX_LENGTH} characters.`
        : '';
}


/** The body with the trimmed comment, or unchanged when there is none. */
export function withComment<T extends object>(body: T, comment: string): T {
    const trimmed = comment.trim();

    return trimmed ? { ...body, comment: trimmed } : body;
}
