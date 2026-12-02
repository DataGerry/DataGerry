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
import { ScopeFilter, ScopeFilterPayload } from '../models/scope-filter.model';
import { AccessResourceService } from './access-resource.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Filter writes take no comment and leave no access history. */
@Injectable({ providedIn: 'root' })
export class ScopeFilterService extends AccessResourceService<ScopeFilter, ScopeFilterPayload, never> {
    public servicePrefix = 'access/scope_filters';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public postScopeFilter(payload: ScopeFilterPayload): Observable<ScopeFilter> {
        return this.createItem(payload);
    }


    public putScopeFilter(publicId: number, changes: Partial<ScopeFilterPayload>): Observable<ScopeFilter> {
        return this.updateItem(publicId, changes);
    }


    /** Assignments made from the filter keep their conditions. */
    public deleteScopeFilter(publicId: number): Observable<ScopeFilter> {
        return this.deleteItem(publicId);
    }
}
