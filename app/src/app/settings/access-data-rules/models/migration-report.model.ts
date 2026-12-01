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
import { AccessControlList } from 'src/app/modules/acl/acl.types';
import { Assignment } from './assignment.model';
import { ScopeRole } from './scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export interface MigrationReportType {
    type_id: number;
    acl: AccessControlList;
    role_ids: number[];
    assignment_ids: number[];
    /** Groups the old ACL named that no longer existed. */
    dropped_group_ids: number[];
}

export interface MigrationReport {
    /** "complete" once the run finished. */
    status: string;
    started_at: { $date: number };
    completed_at: { $date: number } | null;
    existing_group_ids: number[];
    types: MigrationReportType[];
    inactive_type_ids: number[];
    roles: ScopeRole[];
    assignments: Assignment[];
}

export interface MigrationLabels {
    types: ReadonlyMap<number, string>;
    groups: ReadonlyMap<number, string>;
}

/** One translated Type as the Migration tab lists it. */
export interface MigrationTypeRow {
    type_id: number;
    typeLabel: string;
    oldAcl: string[];
    roles: string[];
    assignments: string[];
    droppedGroups: string[];
}
