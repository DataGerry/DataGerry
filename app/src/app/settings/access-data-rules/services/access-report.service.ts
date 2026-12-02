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
import { Observable, of } from 'rxjs';
import { catchError, map } from 'rxjs/operators';

import { ApiCallService } from 'src/app/services/api-call.service';
import { BaseApiService } from 'src/app/core/services/base-api.service';
import { APIGetSingleResponse } from 'src/app/services/models/api-response';
import { MigrationReport } from '../models/migration-report.model';
import { TypeAccess } from '../models/type-access.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class AccessReportService extends BaseApiService<TypeAccess> {
    public servicePrefix = 'access';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public getTypeAssignments(typeId: number): Observable<TypeAccess> {
        return this.handleGetRequest<APIGetSingleResponse<TypeAccess>>(`${this.servicePrefix}/types/${typeId}/assignments`)
            .pipe(map(response => response.result));
    }


    /** Answers 404 when no access migration wrote a report. */
    public getMigrationReport(): Observable<MigrationReport> {
        return this.handleGetRequest<APIGetSingleResponse<MigrationReport>>(`${this.servicePrefix}/migration_report`)
            .pipe(map(response => response.result));
    }


    /** False on the 404 of a database without a migration, and on any other failure. */
    public hasMigrationReport(): Observable<boolean> {
        return this.api.callHead(`${this.servicePrefix}/migration_report`, this.httpOptions).pipe(
            map(() => true),
            catchError(() => of(false))
        );
    }
}
