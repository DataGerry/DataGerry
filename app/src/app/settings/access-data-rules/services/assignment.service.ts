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
import { Assignment, AssignmentPayload, AssignmentUsage } from '../models/assignment.model';
import {
    AssignmentScopeCheck,
    AssignmentSimulation,
    AssignmentSimulationRequest
} from '../models/assignment-simulation.model';
import { AccessResourceService } from './access-resource.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class AssignmentService extends AccessResourceService<Assignment, AssignmentPayload, AssignmentUsage> {
    public servicePrefix = 'access/assignments';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public postAssignment(payload: AssignmentPayload, unrestrict = false, comment = ''): Observable<Assignment> {
        return this.createItem(payload, unrestrict, comment);
    }


    public putAssignment(
        publicId: number,
        changes: Partial<AssignmentPayload>,
        unrestrict = false,
        comment = ''
    ): Observable<Assignment> {
        return this.updateItem(publicId, changes, unrestrict, comment);
    }


    /** Confirmed by the word ASSIGNMENT_DELETE_CONFIRM_WORD, as the user typed it. */
    public deleteAssignment(
        publicId: number,
        confirm: string,
        unrestrict = false,
        comment = ''
    ): Observable<Assignment> {
        return this.deleteItem(publicId, unrestrict, comment, confirm);
    }


    /** Judges the scope as a save would and answers it cast and canonical; writes nothing. */
    public checkScope(check: AssignmentScopeCheck): Observable<AssignmentScopeCheck> {
        return this.handlePostRequest<APIGetSingleResponse<AssignmentScopeCheck>>(`${this.servicePrefix}/check`, check)
            .pipe(map(response => response.result));
    }


    /** What the assignment would reach within the caller's own view; writes nothing. */
    public simulate(request: AssignmentSimulationRequest): Observable<AssignmentSimulation> {
        return this.handlePostRequest<APIGetSingleResponse<AssignmentSimulation>>(`${this.servicePrefix}/simulate`, request)
            .pipe(map(response => response.result));
    }
}
