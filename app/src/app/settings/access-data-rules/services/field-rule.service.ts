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

import { ApiCallService } from 'src/app/services/api-call.service';
import { APIGetSingleResponse } from 'src/app/services/models/api-response';
import {
    FieldRule,
    FieldRuleCheckRequest,
    FieldRuleCheckResult,
    FieldRulePayload
} from '../models/field-rule.model';
import { AccessResourceService } from './access-resource.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class FieldRuleService extends AccessResourceService<FieldRule, FieldRulePayload, never> {
    public servicePrefix = 'access/field_rules';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public postFieldRule(payload: FieldRulePayload, comment = ''): Observable<FieldRule> {
        return this.createItem(payload, false, comment);
    }


    /** The name cannot change; the whole rule is judged again. */
    public putFieldRule(
        publicId: number,
        changes: Partial<Omit<FieldRulePayload, 'name'>>,
        comment = ''
    ): Observable<FieldRule> {
        return this.updateItem(publicId, changes, false, comment);
    }


    public deleteFieldRule(publicId: number, comment = ''): Observable<FieldRule> {
        return this.deleteItem(publicId, false, comment);
    }


    /** Judged exactly like a save, every problem in one 400; stores nothing. */
    public checkFieldRule(request: FieldRuleCheckRequest): Observable<FieldRuleCheckResult> {
        return this.handlePostRequest<APIGetSingleResponse<FieldRuleCheckResult>>(`${this.servicePrefix}/check`, request)
            .pipe(map(response => response.result));
    }
}
