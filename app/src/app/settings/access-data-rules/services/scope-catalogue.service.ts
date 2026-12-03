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
import { catchError, map, shareReplay } from 'rxjs/operators';

import { ApiCallService } from 'src/app/services/api-call.service';
import { BaseApiService } from 'src/app/core/services/base-api.service';
import { APIGetSingleResponse } from 'src/app/services/models/api-response';
import { ScopeCatalogue } from '../models/scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class ScopeCatalogueService extends BaseApiService<ScopeCatalogue> {
    public servicePrefix = 'access/scope_catalogue';

    private catalogue$: Observable<ScopeCatalogue> | null = null;

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Loaded once per session; a failed load is retried on the next call. */
    public getCatalogue(): Observable<ScopeCatalogue> {
        if (!this.catalogue$) {
            this.catalogue$ = this.handleGetRequest<APIGetSingleResponse<ScopeCatalogue>>(this.servicePrefix).pipe(
                map(response => response.result),
                catchError(error => {
                    this.catalogue$ = null;
                    throw error;
                }),
                shareReplay({ bufferSize: 1, refCount: false })
            );
        }

        return this.catalogue$;
    }
}
