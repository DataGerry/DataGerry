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
/* ------------------------------------------------------------------------------------------------------------------ */

/** What the access chip in the Type header says. */
export interface TypeAccessSummary {
    label: string;
    tone: ButtonTone;
    icon: string;
}

export const TYPE_ACCESS_OPERATION_LABELS: Readonly<Record<AccessOperation, string>> = {
    view: 'See them',
    create: 'Add new ones',
    edit: 'Change them',
    delete: 'Delete them'
};

/** One assignment reaching the Type, as the access card lists it. */
export interface TypeAccessEntry {
    assignmentId: number;
    groupLabel: string;
    roleName: string;
    operations: string;
}
