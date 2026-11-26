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
import { PERSON_SYNC_EDIT_RIGHT } from 'src/app/management/models/person-sync';
import { ACCESS_VIEW_RIGHT } from './access-rights.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export type AccessCountKey = 'field-classes' | 'scope-roles' | 'assignments';

export type AccessCounts = Partial<Record<AccessCountKey, number>>;

export interface AccessDataRulesTab {
    path: string;
    label: string;
    right: string;
    /** Set on the access rule tabs; their item count shows beside the label. */
    countKey?: AccessCountKey;
}

/** Ordered so the first page a user may open is the first access rule tab. */
export const ACCESS_DATA_RULES_TABS: readonly AccessDataRulesTab[] = [
    { path: 'field-classes', label: 'Field Classes', right: ACCESS_VIEW_RIGHT, countKey: 'field-classes' },
    { path: 'scope-roles', label: 'Scope Roles', right: ACCESS_VIEW_RIGHT, countKey: 'scope-roles' },
    { path: 'assignments', label: 'Assignments', right: ACCESS_VIEW_RIGHT, countKey: 'assignments' },
    { path: 'person-sync', label: 'Sync settings', right: PERSON_SYNC_EDIT_RIGHT }
];
