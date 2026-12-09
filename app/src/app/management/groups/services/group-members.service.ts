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
import { inject, Injectable } from '@angular/core';
import { map, Observable } from 'rxjs';

import { UserService } from '../../services/user.service';
import { ToastService } from '../../../layout/toast/toast.service';
import { PermissionService } from '../../../modules/auth/services/permission.service';

import { User } from '../../models/user';
import { GROUP_MEMBERS_EDIT_RIGHT, GroupMemberOption, GroupMembersChangeResponse } from '../../models/group';
import { describeMembersChange } from '../utils/group-members.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class GroupMembersService {

    private readonly userService = inject(UserService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);

    /* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** The backend refuses a members change without this right, so the Users field is hidden without it. */
    public canEditMembers(): boolean {
        return this.permissionService.canAccess([GROUP_MEMBERS_EDIT_RIGHT]);
    }


    public loadUsers(): Observable<User[]> {
        return this.userService.getUsers({ filter: undefined, limit: 0, sort: 'user_name', order: 1, page: 1 }).pipe(
            map(response => (response?.results ?? []) as User[])
        );
    }


    public reportChange(response: GroupMembersChangeResponse | null, options: readonly GroupMemberOption[]): void {
        if (!response) {
            return;
        }

        const userNames = new Map(options.map(option => [option.public_id, option.label]));
        const messages = describeMembersChange(response, userNames);

        if (messages.success) {
            this.toastService.success(messages.success);
        }

        if (messages.info) {
            this.toastService.info(messages.info);
        }

        if (messages.warning) {
            this.toastService.warning(messages.warning);
        }
    }
}
