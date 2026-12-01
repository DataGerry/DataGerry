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
import {
    MigrationLabels,
    MigrationReport,
    MigrationRightsRow,
    MigrationTypeRow
} from '../models/migration-report.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const OLD_PERMISSION_ORDER = ['READ', 'CREATE', 'UPDATE', 'DELETE'];
const OLD_PERMISSION_LABELS: Record<string, string> = { READ: 'Read', CREATE: 'Create', UPDATE: 'Update', DELETE: 'Delete' };


export function buildMigrationRows(report: MigrationReport, labels: MigrationLabels): MigrationTypeRow[] {
    const roleNames = new Map((report.roles ?? []).map(role => [role.public_id, role.name]));
    const assignments = new Map((report.assignments ?? []).map(assignment => [assignment.public_id, assignment]));
    const groupLabel = (groupId: number) => labels.groups.get(groupId) ?? `Group ${groupId}`;
    const roleName = (roleId: number) => roleNames.get(roleId) ?? `Scope role ${roleId}`;

    return (report.types ?? []).map(entry => ({
        type_id: entry.type_id,
        typeLabel: labels.types.get(entry.type_id) ?? `Type ${entry.type_id}`,
        oldAcl: Object.entries(entry.acl?.groups?.includes ?? {}).map(([groupId, permissions]) =>
            `${groupLabel(Number(groupId))}: ${describeOldPermissions(permissions)}`
        ),
        roles: entry.role_ids.map(roleName),
        assignments: entry.assignment_ids.map(assignmentId => {
            const assignment = assignments.get(assignmentId);

            return assignment
                ? `${groupLabel(assignment.group_id)} - ${roleName(assignment.role_id)}`
                : `Assignment ${assignmentId}`;
        }),
        droppedGroups: entry.dropped_group_ids.map(groupId => `Group ${groupId}`)
    }));
}


/** Every Type the report names, for one label lookup. */
export function migrationTypeIds(report: MigrationReport): number[] {
    return [...new Set([...(report.types ?? []).map(entry => entry.type_id), ...(report.inactive_type_ids ?? [])])];
}


/** The groups the access rights migration gave rights, one row each. */
export function buildRightsRows(report: MigrationReport, labels: MigrationLabels): MigrationRightsRow[] {
    return (report.rights?.groups ?? []).map(entry => ({
        group_id: entry.group_id,
        groupLabel: labels.groups.get(entry.group_id) ?? `Group ${entry.group_id}`,
        granted: entry.granted.join(', ')
    }));
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function describeOldPermissions(permissions: readonly string[]): string {
    return [...permissions]
        .sort((a, b) => OLD_PERMISSION_ORDER.indexOf(a) - OLD_PERMISSION_ORDER.indexOf(b))
        .map(permission => OLD_PERMISSION_LABELS[permission] ?? permission)
        .join(', ');
}
