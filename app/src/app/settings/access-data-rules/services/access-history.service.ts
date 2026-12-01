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
import { HttpParams, HttpResponse } from '@angular/common/http';
import { Observable } from 'rxjs';
import { map } from 'rxjs/operators';

import { BaseApiService } from 'src/app/core/services/base-api.service';
import { ApiCallService, httpFileOptions } from 'src/app/services/api-call.service';
import {
    APIGetMultiResponse,
    APIGetSingleResponse,
    APIUpdateSingleResponse
} from 'src/app/services/models/api-response';
import {
    AccessHistoryEntry,
    AccessHistoryExportFormat,
    AccessHistoryFilter,
    AccessHistoryListParams,
    AccessHistorySettings
} from '../models/access-history.model';
import { withComment } from '../utils/access-comment.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The change history of the access rules; entries cannot be changed or deleted. */
@Injectable({ providedIn: 'root' })
export class AccessHistoryService extends BaseApiService<AccessHistoryEntry> {
    public servicePrefix = 'access/history';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Newest first unless a sort is given. */
    public getList(params: AccessHistoryListParams = {}): Observable<APIGetMultiResponse<AccessHistoryEntry>> {
        let httpParams = this.withFilter(new HttpParams()
            .set('page', params.page ?? 1)
            .set('limit', params.limit ?? 10), params);

        if (params.sort) {
            httpParams = httpParams.set('sort', params.sort).set('order', params.order ?? -1);
        }

        return this.handleGetRequest<APIGetMultiResponse<AccessHistoryEntry>>(this.servicePrefix, httpParams);
    }


    public getEntry(publicId: number): Observable<AccessHistoryEntry> {
        return this.handleGetRequest<APIGetSingleResponse<AccessHistoryEntry>>(`${this.servicePrefix}/${publicId}`)
            .pipe(map(response => response.result));
    }


    /** The same filters as the list, at most 100,000 entries. */
    public exportHistory(format: AccessHistoryExportFormat, filter: AccessHistoryFilter): Observable<HttpResponse<Blob>> {
        const params = this.withFilter(new HttpParams().set('format', format), filter);

        return this.api.callGet<Blob>(`${this.servicePrefix}/export`, { ...httpFileOptions, params });
    }


    public getSettings(): Observable<AccessHistorySettings> {
        return this.handleGetRequest<APIGetSingleResponse<AccessHistorySettings>>(`${this.servicePrefix}/settings`)
            .pipe(map(response => response.result));
    }


    /** The change is recorded in the history itself. */
    public putSettings(settings: AccessHistorySettings, comment = ''): Observable<AccessHistorySettings> {
        return this.handlePutRequest<APIUpdateSingleResponse<AccessHistorySettings>>(
            `${this.servicePrefix}/settings`,
            withComment(settings, comment)
        ).pipe(map(response => response.result));
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private withFilter(params: HttpParams, filter: AccessHistoryFilter): HttpParams {
        let filtered = params;
        const search = filter.search?.trim();

        if (filter.groupId != null) {
            filtered = filtered.set('group_id', filter.groupId);
        }

        if (filter.kind) {
            filtered = filtered.set('kind', filter.kind);
        }

        if (filter.documentId) {
            filtered = filtered.set('document_id', filter.documentId);
        }

        return search ? filtered.set('search', search) : filtered;
    }
}
