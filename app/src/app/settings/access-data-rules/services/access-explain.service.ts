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
import { HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { map } from 'rxjs/operators';

import { BaseApiService } from 'src/app/core/services/base-api.service';
import { ApiCallService } from 'src/app/services/api-call.service';
import { APIGetSingleResponse } from 'src/app/services/models/api-response';
import { ObjectExplanation, UserExplanation } from '../models/access-explain.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Why users and user groups may (not) act on an object; answers no field value */
@Injectable({ providedIn: 'root' })
export class AccessExplainService extends BaseApiService<ObjectExplanation> {
    public servicePrefix = 'access';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Needs base.access.view and base.user-management.user.view, and the caller must see the object. */
    public explainUser(userId: number, objectId: number): Observable<UserExplanation> {
        const params = new HttpParams().set('user_id', userId).set('object_id', objectId);

        return this.handleGetRequest<APIGetSingleResponse<UserExplanation>>(`${this.servicePrefix}/explain`, params)
            .pipe(map(response => response.result));
    }


    /** Every user group, each judged by its own rights and assignments. */
    public explainObject(objectId: number): Observable<ObjectExplanation> {
        return this.handleGetRequest<APIGetSingleResponse<ObjectExplanation>>(
            `${this.servicePrefix}/objects/${objectId}/explain`
        ).pipe(map(response => response.result));
    }
}
