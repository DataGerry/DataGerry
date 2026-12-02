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

import { TypeService } from 'src/app/framework/services/type.service';
import { ScopeRoleTypeOption } from '../models/scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The Types the caller may read, for filters and for naming Types by id. */
@Injectable({ providedIn: 'root' })
export class AccessTypeOptionsService {
    private readonly typeService = inject(TypeService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public getTypeOptions(): Observable<ScopeRoleTypeOption[]> {
        return this.typeService.getTypes({
            filter: undefined,
            projection: { public_id: 1, label: 1 },
            limit: 0,
            sort: 'label',
            order: 1,
            page: 1
        }).pipe(
            map(response => (response?.results ?? []).map(type => ({ public_id: type.public_id, label: type.label })))
        );
    }


    public getTypeLabels(): Observable<ReadonlyMap<number, string>> {
        return this.getTypeOptions().pipe(map(options => new Map(options.map(option => [option.public_id, option.label]))));
    }
}
