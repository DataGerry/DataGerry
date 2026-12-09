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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Injectable } from '@angular/core';
import { HttpParams, HttpResponse } from '@angular/common/http';

import { BehaviorSubject, Observable, map } from 'rxjs';

import { ApiCallService, httpObserveOptions } from '../../../services/api-call.service';

import { Right } from '../../../management/models/right';
import { UserRights } from '../models/responses';
import { APIGetSingleResponse } from '../../../services/models/api-response';
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { isOperationAllowed } from '../utils/allowed-operations.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({
    providedIn: 'root'
})
export class PermissionService {
    // Right storage
    private currentUserRightListSubject: BehaviorSubject<Right[]>;
    public currentUserRightList: Observable<Right[]>;

/* -------------------------------------------------- GETTER/SETTER ------------------------------------------------- */

    public get currentUserRights(): Right[] {
        if (this.currentUserRightListSubject.value == null) {
            return [];
        }

        return this.currentUserRightListSubject.value;
    }

/* ------------------------------------------------------------------------------------------------------------------ */
/*                                                     LIFE CYCLE                                                     */
/* ------------------------------------------------------------------------------------------------------------------ */

    constructor(private api: ApiCallService) {
        this.currentUserRightListSubject = new BehaviorSubject<Right[]>(
            JSON.parse(localStorage.getItem('current-user-rights'))
        );

        this.currentUserRightList = this.currentUserRightListSubject.asObservable();
    }


    /** Stores the effective rights: the union of all the user's groups' rights. */
    public storeUserRights(rights: Right[]): void {
        localStorage.setItem('current-user-rights', JSON.stringify(rights ?? []));
        this.currentUserRightListSubject.next(rights ?? []);
    }


    public loadUserRights(userID: number): Observable<UserRights> {
        const options = { ...httpObserveOptions, params: new HttpParams() };

        return this.api.callGet<UserRights>(`users/${ userID }/rights`, options).pipe(
            map((apiResponse: HttpResponse<APIGetSingleResponse<UserRights>>) => {
                const userRights = apiResponse.body.result;
                this.storeUserRights(userRights.rights);

                return userRights;
            })
        );
    }


    public clearUserRightStorage() {
        localStorage.removeItem('current-user-rights');
        this.currentUserRightListSubject.next(null);
    }


    public hasRight(rightName: string): boolean {
        return !!this.currentUserRights.find(right => right.name === rightName);
    }


    public hasExtendedRight(rightName: string): boolean {
        let status = false;
        rightName = rightName.substring(0, rightName.lastIndexOf('.'));

        if (this.hasRight(`${ rightName }.*`)) {
            status = true;
        } else {
            if (rightName === 'base') {
                return false;
            }
            status = this.hasExtendedRight(rightName);
        }

        return status;
    }


    /** At least one of the rights, directly or through a wildcard. */
    public canAccessAny(rightNames: readonly string[]): boolean {
        return rightNames.some(right => this.hasRight(right) || this.hasExtendedRight(right));
    }


    /** Every right, plus the Type's allowed operations when requirements are given. */
    public canAccess(
        rightNames: string[],
        allowedOperations?: AccessOperation[],
        requirements?: AccessOperation | AccessOperation[]
    ): boolean {
        const hasRights = rightNames.length > 0
            && rightNames.every(right => this.hasRight(right) || this.hasExtendedRight(right));

        if (!hasRights || !requirements) {
            return hasRights;
        }

        return isOperationAllowed(allowedOperations, requirements);
    }
}