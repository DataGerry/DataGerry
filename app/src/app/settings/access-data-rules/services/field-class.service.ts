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
import {
    FieldClass,
    FieldClassCreateResponse,
    FieldClassPayload,
    FieldClassUpdate,
    FieldClassUsage
} from '../models/field-class.model';
import { withComment } from '../utils/access-comment.utils';
import { AccessResourceService } from './access-resource.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class FieldClassService extends AccessResourceService<FieldClass, FieldClassPayload, FieldClassUsage> {
    public servicePrefix = 'access/field_classes';

    constructor(protected api: ApiCallService) {
        super(api);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public getUsage(publicId: number): Observable<FieldClassUsage> {
        return this.getItemUsage(publicId);
    }


    /** Answers the class and the picked fields that got it. */
    public postFieldClass(payload: FieldClassPayload, comment = ''): Observable<FieldClassCreateResponse> {
        return this.handlePostRequest<FieldClassCreateResponse>(this.servicePrefix, withComment(payload, comment));
    }


    /** The name cannot change. */
    public putFieldClass(publicId: number, changes: FieldClassUpdate, comment = ''): Observable<FieldClass> {
        return this.updateItem(publicId, changes, comment);
    }


    /** Confirmed by the class's name; it is taken out of every role granting it and off every field carrying it. */
    public deleteFieldClass(publicId: number, confirm: string, comment = ''): Observable<FieldClass> {
        return this.deleteItem(publicId, comment, confirm);
    }
}
