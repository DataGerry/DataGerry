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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { Injectable, inject } from '@angular/core';
import { HttpResponse } from '@angular/common/http';

import { Observable, catchError, forkJoin, map, of } from 'rxjs';

import { ApiCallService } from 'src/app/services/api-call.service';
import { PersonFieldUsageResponse, PersonSelectorNarrowing } from '../../models/person-field-usage';
import { describePersonSelectorConflicts } from '../type-builder/utils/person-selector-narrowing.util';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class PersonFieldUsageService {

    private readonly api = inject(ApiCallService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public getUsage(typeID: number, fieldName: string): Observable<PersonFieldUsageResponse> {
        return this.api.callGet<PersonFieldUsageResponse>(
            `types/person_field_usage/${typeID}/${encodeURIComponent(fieldName)}`
        ).pipe(
            map((apiResponse: HttpResponse<PersonFieldUsageResponse>) => apiResponse.body)
        );
    }


    /** Problems the narrowings would cause; a failed check reports none, as the update route still refuses. */
    public findConflicts(typeID: number, narrowings: ReadonlyArray<PersonSelectorNarrowing>): Observable<string[]> {
        if (!narrowings.length) {
            return of([]);
        }

        return forkJoin(narrowings.map(narrowing => this.getUsage(typeID, narrowing.name).pipe(
            map(usage => describePersonSelectorConflicts(narrowing, usage)),
            catchError(() => of<string[]>([]))
        ))).pipe(
            map(problems => problems.flat())
        );
    }
}
