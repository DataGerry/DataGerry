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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, map, of, shareReplay } from 'rxjs';

import { UserService } from 'src/app/management/services/user.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { USER_VIEW_RIGHT } from '../models/access-rights.model';
import { ScopeOption } from '../models/scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The users an author or last editor condition can pick, by id. */
@Injectable({ providedIn: 'root' })
export class ScopeUserOptionsService {
    private readonly userService = inject(UserService);
    private readonly permissionService = inject(PermissionService);

    private options$: Observable<ScopeOption[]> | null = null;

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Loaded once per session; empty without the right to view users, so the id is typed instead. */
    public getUserOptions(): Observable<ScopeOption[]> {
        if (!this.canViewUsers()) {
            return of([]);
        }

        if (!this.options$) {
            this.options$ = this.userService.getUsers({ filter: undefined, limit: 0, sort: 'user_name', order: 1, page: 1 })
                .pipe(
                    map(response => (response?.results ?? []).map(user => ({
                        value: String(user.public_id),
                        label: `${user.user_name} (#${user.public_id})`
                    }))),
                    catchError(() => {
                        this.options$ = null;
                        return of([]);
                    }),
                    shareReplay({ bufferSize: 1, refCount: false })
                );
        }

        return this.options$;
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private canViewUsers(): boolean {
        return this.permissionService.hasRight(USER_VIEW_RIGHT) || this.permissionService.hasExtendedRight(USER_VIEW_RIGHT);
    }
}
