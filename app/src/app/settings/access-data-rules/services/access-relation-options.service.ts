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
import { Injectable, inject } from '@angular/core';
import { Observable, map } from 'rxjs';

import { RelationService } from 'src/app/framework/services/relaion.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { RELATION_VIEW_RIGHT, ScopeOption } from '../models/scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The relations a related_to condition may narrow to. */
@Injectable({ providedIn: 'root' })
export class AccessRelationOptionsService {
    private readonly relationService = inject(RelationService);
    private readonly permissionService = inject(PermissionService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public canListRelations(): boolean {
        return this.permissionService.hasRight(RELATION_VIEW_RIGHT)
            || this.permissionService.hasExtendedRight(RELATION_VIEW_RIGHT);
    }


    /** Values are ids as text, as the condition row keeps them. */
    public getRelationOptions(): Observable<ScopeOption[]> {
        return this.relationService.getRelations({
            filter: undefined,
            projection: { public_id: 1, relation_name: 1 },
            limit: 0,
            sort: 'relation_name',
            order: 1,
            page: 1
        }).pipe(
            map(response => (response?.results ?? []).map(relation => ({
                value: String(relation.public_id),
                label: relation.relation_name || `Relation ${relation.public_id}`
            })))
        );
    }
}
