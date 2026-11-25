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

import { ApiCallService } from 'src/app/services/api-call.service';
import { Assignment, AssignmentPayload, AssignmentUsage } from '../models/assignment.model';
import { AccessResourceService } from './access-resource.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class AssignmentService extends AccessResourceService<Assignment, AssignmentPayload, AssignmentUsage> {
    public servicePrefix = 'access/assignments';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public postAssignment(payload: AssignmentPayload, unrestrict = false): Observable<Assignment> {
        return this.createItem(payload, unrestrict);
    }


    public putAssignment(publicId: number, changes: Partial<AssignmentPayload>, unrestrict = false): Observable<Assignment> {
        return this.updateItem(publicId, changes, unrestrict);
    }


    public deleteAssignment(publicId: number, unrestrict = false): Observable<Assignment> {
        return this.deleteItem(publicId, unrestrict);
    }
}
