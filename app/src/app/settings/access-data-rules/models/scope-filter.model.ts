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

import { ScopeCondition } from './scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export const SCOPE_FILTER_NAME_MAX_LENGTH = 255;

/** A named condition list; picking it copies the conditions, so a filter never decides anyone's access. */
export interface ScopeFilter {
    public_id: number;
    name: string;
    description: string;
    /** Stored canonical, so it may come back in another order than sent. */
    scope: ScopeCondition[];
}

export type ScopeFilterPayload = Omit<ScopeFilter, 'public_id'>;

/** What the filter dialogs need from the assignment dialog that opens them. */
export interface ScopeFilterDialogContext {
    /** Shows the save, edit and delete actions; the backend still checks the right. */
    canEdit: boolean;
    fieldLabels: ReadonlyMap<string, string>;
    /** The assignment's complete conditions, offered to replace a filter's; null while incomplete. */
    currentScope: ScopeCondition[] | null;
}

export type ScopeFilterForm = FormGroup<{
    name: FormControl<string>;
    description: FormControl<string>;
    replaceScope: FormControl<boolean>;
}>;
