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
import { map } from 'rxjs/operators';

import { BaseApiService } from 'src/app/core/services/base-api.service';
import { ApiCallService } from 'src/app/services/api-call.service';
import { APIGetSingleResponse, APIInsertSingleResponse } from 'src/app/services/models/api-response';
import { AccessRuleCheck, AccessRuleRequest, AccessRuleSaveResult } from '../models/rule-wizard.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A scope role and its assignment, judged and written together. */
@Injectable({ providedIn: 'root' })
export class AccessRuleService extends BaseApiService<AccessRuleSaveResult> {
    public servicePrefix = 'access/rules';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Judges and simulates the rule as the save would; writes nothing. */
    public checkRule(request: AccessRuleRequest): Observable<AccessRuleCheck> {
        return this.handlePostRequest<APIGetSingleResponse<AccessRuleCheck>>(`${this.servicePrefix}/check`, request)
            .pipe(map(response => response.result));
    }


    /** Writes the role (unless an identical one is reused) and the assignment, or nothing. */
    public saveRule(request: AccessRuleRequest, unrestrict = false): Observable<AccessRuleSaveResult> {
        const url = unrestrict ? `${this.servicePrefix}?unrestrict=true` : this.servicePrefix;

        return this.handlePostRequest<APIInsertSingleResponse<AccessRuleSaveResult>>(url, request)
            .pipe(map(response => response.raw));
    }
}
