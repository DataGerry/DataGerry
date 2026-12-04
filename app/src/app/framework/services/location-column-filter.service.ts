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
import { inject, Injectable } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';

import { catchError, forkJoin, map, Observable, of } from 'rxjs';

import { LocationService } from './location.service';
import { PermissionService } from '../../modules/auth/services/permission.service';
import { LocationLookupStatus, LocationTermLookup } from '../models/location-column-filter.model';
import { collectLocationIdsByName } from '../utils/location-tree-match.util';
/* ------------------------------------------------------------------------------------------------------------------ */

const LOCATION_VIEW_RIGHT = 'base.framework.location.view';

/** The tree search has no size limit, so a one-letter term is not sent. */
const MIN_TERM_LENGTH = 2;

@Injectable({
    providedIn: 'root'
})
export class LocationColumnFilterService {
    private readonly locationService = inject(LocationService);
    private readonly permissionService = inject(PermissionService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Finds, per term, the locations whose own name contains it. */
    public lookupTerms(terms: string[]): Observable<LocationTermLookup> {
        const searchableTerms = [...new Set(terms)].filter(term => term.length >= MIN_TERM_LENGTH);

        if (searchableTerms.length === 0) {
            return of({ status: 'resolved', idsByTerm: new Map() });
        }

        if (!this.permissionService.canAccess([LOCATION_VIEW_RIGHT])) {
            return of(this.matchNothing(searchableTerms, 'unavailable'));
        }

        const lookups = searchableTerms.map(term => this.locationService.searchTree(term).pipe(
            map(nodes => [term, collectLocationIdsByName(nodes, term)] as [string, number[]])
        ));

        return forkJoin(lookups).pipe(
            map((entries): LocationTermLookup => ({ status: 'resolved', idsByTerm: new Map(entries) })),
            catchError((error: HttpErrorResponse) => of(
                this.matchNothing(searchableTerms, error?.status === 403 ? 'unavailable' : 'failed')
            ))
        );
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private matchNothing(terms: string[], status: LocationLookupStatus): LocationTermLookup {
        return { status, idsByTerm: new Map(terms.map(term => [term, []])) };
    }
}
