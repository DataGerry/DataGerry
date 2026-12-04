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
import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';

import { of, throwError } from 'rxjs';

import { LocationService, LocationTreeSearchNode } from './location.service';
import { PermissionService } from '../../modules/auth/services/permission.service';
import { LocationColumnFilterService } from './location-column-filter.service';
import { LocationTermLookup } from '../models/location-column-filter.model';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('LocationColumnFilterService', () => {
    let service: LocationColumnFilterService;
    let locationService: jasmine.SpyObj<LocationService>;
    let permissionService: jasmine.SpyObj<PermissionService>;

    const fuldaTree: LocationTreeSearchNode[] = [{
        public_id: 1, name: 'Root', parent: 0, object_id: 0, icon: '',
        children: [{ public_id: 24, name: 'Fulda', parent: 1, object_id: 40, icon: '', children: [] }]
    }];

    const lookup = (terms: string[]): LocationTermLookup => {
        let result: LocationTermLookup | undefined;
        service.lookupTerms(terms).subscribe(answer => result = answer);
        return result;
    };

    beforeEach(() => {
        locationService = jasmine.createSpyObj<LocationService>('LocationService', ['searchTree']);
        permissionService = jasmine.createSpyObj<PermissionService>('PermissionService', ['canAccess']);
        locationService.searchTree.and.returnValue(of(fuldaTree));
        permissionService.canAccess.and.returnValue(true);

        TestBed.configureTestingModule({
            providers: [
                { provide: LocationService, useValue: locationService },
                { provide: PermissionService, useValue: permissionService }
            ]
        });

        service = TestBed.inject(LocationColumnFilterService);
    });

    it('answers the matching location ids per term', () => {
        const result = lookup(['fulda']);

        expect(locationService.searchTree).toHaveBeenCalledOnceWith('fulda');
        expect(result.status).toBe('resolved');
        expect(result.idsByTerm.get('fulda')).toEqual([24]);
    });

    it('searches each term once', () => {
        lookup(['fulda', 'fulda']);

        expect(locationService.searchTree).toHaveBeenCalledTimes(1);
    });

    it('does not search a term shorter than two characters', () => {
        const result = lookup(['f', '']);

        expect(locationService.searchTree).not.toHaveBeenCalled();
        expect(result.idsByTerm.has('f')).toBeFalse();
    });

    it('matches nothing without the location view right, without a request', () => {
        permissionService.canAccess.and.returnValue(false);

        const result = lookup(['fulda']);

        expect(locationService.searchTree).not.toHaveBeenCalled();
        expect(result.status).toBe('unavailable');
        expect(result.idsByTerm.get('fulda')).toEqual([]);
    });

    it('treats a 403 as unavailable', () => {
        locationService.searchTree.and.returnValue(throwError(() => new HttpErrorResponse({ status: 403 })));

        const result = lookup(['fulda']);

        expect(result.status).toBe('unavailable');
        expect(result.idsByTerm.get('fulda')).toEqual([]);
    });

    it('reports any other error as failed and matches nothing', () => {
        locationService.searchTree.and.returnValue(throwError(() => new HttpErrorResponse({ status: 500 })));

        const result = lookup(['fulda']);

        expect(result.status).toBe('failed');
        expect(result.idsByTerm.get('fulda')).toEqual([]);
    });
});
