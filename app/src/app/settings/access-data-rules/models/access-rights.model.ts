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
/* ------------------------------------------------------------------------------------------------------------------ */

export const ACCESS_VIEW_RIGHT = 'base.access.view';
export const FIELD_CLASS_EDIT_RIGHT = 'base.access.fieldclass.edit';
export const SCOPE_ROLE_EDIT_RIGHT = 'base.access.scoperole.edit';
export const ASSIGNMENT_EDIT_RIGHT = 'base.access.assignment.edit';
/** Assign roles within the holder's own access. */
export const ASSIGNMENT_DELEGATE_RIGHT = 'base.access.assignment.delegate';
export const FIELD_PROTECTION_EDIT_RIGHT = 'base.access.field.edit';
export const FIELD_RULE_EDIT_RIGHT = 'base.access.fieldrule.edit';
/** Export of the change history and its retention setting. */
export const HISTORY_EXPORT_RIGHT = 'base.access.history.export';
/** Explaining a user's access also needs this right. */
export const USER_VIEW_RIGHT = 'base.user-management.user.view';
/** Explaining an object's access lists every group, so it also needs this right. */
export const GROUP_VIEW_RIGHT = 'base.user-management.group.view';

/** How a refusal names a missing right to the user. */
export const ACCESS_RIGHT_LABELS: Readonly<Record<string, string>> = {
    [ACCESS_VIEW_RIGHT]: 'the right to view access rules',
    [FIELD_CLASS_EDIT_RIGHT]: 'the right to edit field classes',
    [SCOPE_ROLE_EDIT_RIGHT]: 'the right to edit scope roles',
    [ASSIGNMENT_EDIT_RIGHT]: 'the right to edit assignments',
    [ASSIGNMENT_DELEGATE_RIGHT]: 'the right to delegate assignments',
    [FIELD_PROTECTION_EDIT_RIGHT]: 'the right to edit field protection',
    [FIELD_RULE_EDIT_RIGHT]: 'the right to edit Field Rules',
    [HISTORY_EXPORT_RIGHT]: 'the right to export the access history',
    [USER_VIEW_RIGHT]: 'the right to view users',
    [GROUP_VIEW_RIGHT]: 'the right to view user groups'
};
