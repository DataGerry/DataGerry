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
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiCallService } from 'src/app/services/api-call.service';
import { ScopeRole, ScopeRolePayload, ScopeRoleUsage } from '../models/scope-role.model';
import { AccessResourceService } from './access-resource.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class ScopeRoleService extends AccessResourceService<ScopeRole, ScopeRolePayload, ScopeRoleUsage> {
    public servicePrefix = 'access/scope_roles';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public postScopeRole(payload: ScopeRolePayload, comment = ''): Observable<ScopeRole> {
        return this.createItem(payload, false, comment);
    }


    public putScopeRole(
        publicId: number,
        changes: Partial<ScopeRolePayload>,
        unrestrict = false,
        comment = ''
    ): Observable<ScopeRole> {
        return this.updateItem(publicId, changes, unrestrict, comment);
    }


    /** Confirmed by the role's name; the assignments granting it are deleted with it. */
    public deleteScopeRole(publicId: number, confirm: string, unrestrict = false, comment = ''): Observable<ScopeRole> {
        return this.deleteItem(publicId, unrestrict, comment, confirm);
    }
}
