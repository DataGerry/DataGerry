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

export const ACCESS_DATA_RULES_URL = '/settings/access-data-rules';

/** A page opened from the Info & settings drawer instead of the tab bar. */
export interface AccessDataRulesMenuPage {
    /** Font Awesome class shown beside the label in the drawer. */
    icon: string;
    /** Shown under the page title. */
    description: string;
}

export interface AccessDataRulesTab {
    path: string;
    label: string;
    right: string;
    /** Set on the access rule tabs: their order of setup, shown beside the label. */
    step?: number;
    /** One line on what the page is for. */
    summary?: string;
    menu?: AccessDataRulesMenuPage;
}

/** Ordered so the first page a user may open is the first access rule tab. */
export const ACCESS_DATA_RULES_TABS: readonly AccessDataRulesTab[] = [
    {
        path: 'field-classes', label: 'Field Classes', right: ACCESS_VIEW_RIGHT, step: 1,
        summary: 'Named groups of Type fields. A scope role can be allowed to write them.'
    },
    {
        path: 'field-protection', label: 'Field Protection', right: ACCESS_VIEW_RIGHT, step: 2,
        summary: 'Every field once, where it is defined. Put sensitive fields into a field class, mark the ones an '
            + 'audit cares about, and set what a value must look like.'
    },
    {
        path: 'scope-roles', label: 'Scope Roles', right: ACCESS_VIEW_RIGHT, step: 3,
        summary: 'What a role may do: which Types, which operations and which field classes it may write.'
    },
    {
        path: 'assignments', label: 'Assignments', right: ACCESS_VIEW_RIGHT, step: 4,
        summary: 'Which user group holds which scope role.'
    },
    {
        path: 'field-rules', label: 'Field Rules', right: ACCESS_VIEW_RIGHT, step: 5,
        summary: 'Fill fields automatically when someone changes other fields, e.g. stamp the date of a review.'
    },
    {
        path: 'explanation', label: 'Explanation', right: ACCESS_VIEW_RIGHT,
        summary: 'Pick a user and an object to see what that user may do with it, and why.',
        menu: {
            icon: 'fas fa-circle-info',
            description: 'See what one user may do with one object, and why: the user groups, assignments and field '
                + 'access behind each answer.'
        }
    },
    {
        path: 'history', label: 'Change History', right: ACCESS_VIEW_RIGHT,
        summary: 'Who changed which access rule, when, and why.',
        menu: {
            icon: 'fas fa-clock-rotate-left',
            description: 'Every change to the access rules is recorded here: who changed what, and when. Entries '
                + 'cannot be changed.'
        }
    },
    {
        path: 'person-sync', label: 'Sync settings', right: PERSON_SYNC_EDIT_RIGHT,
        summary: 'Keep a person for each user and a person group for each mapped user group.',
        menu: {
            icon: 'fas fa-gear',
            description: 'Keep a person object in the CMDB for each user, and a person group for each mapped user '
                + 'group. Choose the Types they use.'
        }
    }
];

/** Shown only while the backend holds a type ACL migration report. */
export const MIGRATION_TAB: AccessDataRulesTab = { path: 'migration', label: 'Migration', right: ACCESS_VIEW_RIGHT };
