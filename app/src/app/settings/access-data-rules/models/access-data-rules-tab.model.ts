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

export interface AccessDataRulesTab {
    path: string;
    label: string;
    right: string;
    /** Set on the access rule tabs: their order of setup, shown beside the label. */
    step?: number;
    /** The settings page, opened from the header instead of the tab bar. */
    settings?: boolean;
}

/** Ordered so the first page a user may open is the first access rule tab. */
export const ACCESS_DATA_RULES_TABS: readonly AccessDataRulesTab[] = [
    { path: 'field-classes', label: 'Field Classes', right: ACCESS_VIEW_RIGHT, step: 1 },
    { path: 'field-protection', label: 'Field Protection', right: ACCESS_VIEW_RIGHT, step: 2 },
    { path: 'scope-roles', label: 'Scope Roles', right: ACCESS_VIEW_RIGHT, step: 3 },
    { path: 'assignments', label: 'Assignments', right: ACCESS_VIEW_RIGHT, step: 4 },
    { path: 'field-rules', label: 'Field Rules', right: ACCESS_VIEW_RIGHT, step: 5 },
    { path: 'history', label: 'Change History', right: ACCESS_VIEW_RIGHT },
    { path: 'person-sync', label: 'Sync settings', right: PERSON_SYNC_EDIT_RIGHT, settings: true }
];

/** Shown only while the backend holds a type ACL migration report. */
export const MIGRATION_TAB: AccessDataRulesTab = { path: 'migration', label: 'Migration', right: ACCESS_VIEW_RIGHT };
