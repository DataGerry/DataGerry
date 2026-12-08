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
import { unmaskTableSearch } from 'src/app/core/utils/table-search.utils';
import {
    APIDeleteSingleResponse,
    APIGetMultiResponse,
    APIGetSingleResponse,
    APIInsertSingleResponse,
    APIUpdateSingleResponse
} from 'src/app/services/models/api-response';
import { AccessListParams } from '../models/access-list-params.model';
import { withComment } from '../utils/access-comment.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Shared REST calls of the field class, scope role and assignment routes. */
@Injectable()
export abstract class AccessResourceService<TModel, TPayload extends object, TUsage> extends BaseApiService<TModel> {

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public getList(params: AccessListParams = {}): Observable<APIGetMultiResponse<TModel>> {
        return this.handleGetRequest<APIGetMultiResponse<TModel>>(this.servicePrefix, this.buildListParams(params));
    }


    public getOne(publicId: number): Observable<TModel> {
        return this.handleGetRequest<APIGetSingleResponse<TModel>>(`${this.servicePrefix}/${publicId}`)
            .pipe(map(response => response.result));
    }


    public getUsage(publicId: number): Observable<TUsage> {
        return this.handleGetRequest<APIGetSingleResponse<TUsage>>(`${this.servicePrefix}/${publicId}/usage`)
            .pipe(map(response => response.result));
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** The comment is kept only in the change history. */
    protected createItem(payload: TPayload, unrestrict = false, comment = ''): Observable<TModel> {
        return this.handlePostRequest<APIInsertSingleResponse<TModel>>(
            this.withQuery(this.servicePrefix, { unrestrict }),
            withComment(payload, comment)
        ).pipe(map(response => response.raw));
    }


    /** PUT keeps every key it does not receive. */
    protected updateItem(publicId: number, changes: Partial<TPayload>, unrestrict = false, comment = ''): Observable<TModel> {
        const url = this.withQuery(`${this.servicePrefix}/${publicId}`, { unrestrict });

        return this.handlePutRequest<APIUpdateSingleResponse<TModel>>(url, withComment(changes, comment))
            .pipe(map(response => response.result));
    }


    /** `confirm` is what the user typed to confirm, where the route asks for it. */
    protected deleteItem(publicId: number, unrestrict = false, comment = '', confirm = ''): Observable<TModel> {
        const url = this.withQuery(`${this.servicePrefix}/${publicId}`, { unrestrict, comment, confirm });

        return this.handleDeleteRequest<APIDeleteSingleResponse<TModel>>(url)
            .pipe(map(response => response.raw));
    }


    private buildListParams(params: AccessListParams): HttpParams {
        let httpParams = this.buildHttpParams({
            page: params.page ?? 1,
            limit: params.limit ?? 10,
            sort: params.sort ?? 'public_id',
            order: params.order ?? 1,
            filter: params.filter
        });
        const search = unmaskTableSearch(params.search ?? '').trim();

        if (search) {
            httpParams = httpParams.set('search', search);
        }

        if (params.withinReach) {
            httpParams = httpParams.set('within_reach', 'true');
        }

        return params.groupId != null ? httpParams.set('group_id', params.groupId) : httpParams;
    }


    private withQuery(url: string, query: { unrestrict?: boolean; comment?: string; confirm?: string }): string {
        let params = new HttpParams();
        const comment = query.comment?.trim();

        if (query.unrestrict) {
            params = params.set('unrestrict', 'true');
        }

        if (comment) {
            params = params.set('comment', comment);
        }

        if (query.confirm) {
            params = params.set('confirm', query.confirm);
        }

        const queryString = params.toString();

        return queryString ? `${url}?${queryString}` : url;
    }
}
