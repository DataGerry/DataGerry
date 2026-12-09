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
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { ButtonTone } from 'src/app/core/components/base/button/app-button.types';
import { ExplainDetail, ExplainGroupItem } from 'src/app/settings/access-data-rules/models/access-explain.model';
import { TypeAssignment } from 'src/app/settings/access-data-rules/models/type-access.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** What the access chip in the Type header says. */
export interface TypeAccessSummary {
    label: string;
    tone: ButtonTone;
    icon: string;
}

/** The object right each operation needs besides an assignment. */
export const TYPE_OBJECT_RIGHTS: Readonly<Record<AccessOperation, string>> = {
    view: 'base.framework.object.view',
    create: 'base.framework.object.add',
    edit: 'base.framework.object.edit',
    delete: 'base.framework.object.delete'
};

/** A user group with the assignments whose scope role covers the Type. */
export interface TypeGroupAccess {
    group_id: number;
    name: string;
    /** Right names, wildcards included. */
    rights: string[];
    assignments: TypeAssignment[];
}

/** A user group as the access dialog lists and details it. */
export interface TypeGroupExplanation {
    group: TypeGroupAccess;
    item: ExplainGroupItem;
    detail: ExplainDetail;
}

/** The current user, or a user group by its id. */
export type TypeAccessSelection = 'you' | number;

/** Set on the access dialog before it opens. */
export interface TypeAccessExplainOptions {
    typeId: number;
    typeLabel: string;
    typeActive: boolean;
    allowedOperations: AccessOperation[];
    /** Lists the user groups; needs the access and group view rights. */
    showGroups: boolean;
    canManageAssignments: boolean;
}
