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
import { APIGetSingleResponse, APIUpdateSingleResponse } from 'src/app/services/models/api-response';
import {
    FieldProtectionQuery,
    FieldProtectionRow,
    FieldProtectionUpdate,
    PatternTestResult
} from '../models/field-protection.model';
import { withComment } from '../utils/access-comment.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class FieldProtectionService extends BaseApiService<FieldProtectionRow> {
    public servicePrefix = 'access/field_protection';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Every field once, at its source; not paged. */
    public getRows(query: FieldProtectionQuery = {}): Observable<FieldProtectionRow[]> {
        let params = new HttpParams();

        if (query.typeId != null) {
            params = params.set('type_id', query.typeId);
        }

        if (query.groupId != null) {
            params = params.set('group_id', query.groupId);
        }

        return this.handleGetRequest<{ results?: FieldProtectionRow[] } | null>(this.servicePrefix, params)
            .pipe(map(response => response?.results ?? []));
    }


    /** A template's field changes on the template and on every Type carrying it. */
    public updateField(update: FieldProtectionUpdate, comment = ''): Observable<FieldProtectionRow> {
        return this.handlePutRequest<APIUpdateSingleResponse<FieldProtectionRow>>(
            this.servicePrefix,
            withComment(update, comment)
        ).pipe(map(response => response.result));
    }


    /** Judged the way an object write judges a value: the whole value, with a time limit. */
    public testPattern(regex: string, samples: string[]): Observable<PatternTestResult[]> {
        return this.handlePostRequest<APIGetSingleResponse<PatternTestResult[]>>(
            `${this.servicePrefix}/regex_test`,
            { regex, samples }
        ).pipe(map(response => response.result));
    }
}
