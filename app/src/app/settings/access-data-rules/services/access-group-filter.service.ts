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
import { Injectable, inject, signal } from '@angular/core';
import { Observable, map } from 'rxjs';

import { GroupService } from 'src/app/management/services/group.service';
import { AssignmentGroupOption } from '../models/assignment.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The user group picked in the tab bar, shared by every tab that filters by group. Provided by the shell. */
@Injectable()
export class AccessGroupFilterService {
    private readonly groupService = inject(GroupService);
    private readonly selectedGroupId = signal<number | null>(null);

    public readonly groupId = this.selectedGroupId.asReadonly();

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public select(groupId: number | null): void {
        this.selectedGroupId.set(groupId);
    }


    public loadGroups(): Observable<AssignmentGroupOption[]> {
        return this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }).pipe(
            map(response => (response?.results ?? []).map(group => ({ public_id: group.public_id, label: group.label })))
        );
    }
}
