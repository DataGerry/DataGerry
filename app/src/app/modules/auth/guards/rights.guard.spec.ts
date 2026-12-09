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
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import {
    ActivatedRouteSnapshot,
    CanActivateFn,
    Router,
    RouterStateSnapshot,
    UrlTree,
    provideRouter
} from '@angular/router';
import { of } from 'rxjs';

import { allRightsGuard, anyRightGuard } from './rights.guard';
import { PermissionService } from '../services/permission.service';
import { premiumFeatureGuard } from 'src/app/settings/license-management/premium-feature/premium-feature.guard';
import { PremiumFeatureService } from 'src/app/settings/license-management/premium-feature/premium-feature.service';
import { LicenseFeature } from 'src/app/settings/license-management/models/license.model';
import { ISMS_AREA_RIGHTS } from 'src/app/toolbox/isms/utils/isms-rights.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({ template: '', standalone: true })
class BlankComponent {}

describe('rights guards', () => {
    let permissionService: jasmine.SpyObj<PermissionService>;
    let premiumFeatureService: jasmine.SpyObj<PremiumFeatureService>;

    const runGuard = (guard: CanActivateFn) => TestBed.runInInjectionContext(
        () => guard({} as ActivatedRouteSnapshot, {} as RouterStateSnapshot)
    );

    beforeEach(() => {
        permissionService = jasmine.createSpyObj<PermissionService>('PermissionService', ['canAccessAny', 'canAccess']);
        premiumFeatureService = jasmine.createSpyObj<PremiumFeatureService>('PremiumFeatureService', ['ensureAccess']);
        premiumFeatureService.ensureAccess.and.returnValue(of(false));

        TestBed.configureTestingModule({
            providers: [
                provideRouter([
                    {
                        path: 'isms',
                        component: BlankComponent,
                        data: { premiumFeature: LicenseFeature.Isms },
                        canActivate: [() => true, anyRightGuard(ISMS_AREA_RIGHTS), premiumFeatureGuard]
                    },
                    { path: 'error/403', component: BlankComponent }
                ]),
                { provide: PermissionService, useValue: permissionService },
                { provide: PremiumFeatureService, useValue: premiumFeatureService }
            ]
        });
    });

    describe('anyRightGuard', () => {
        it('opens the route when one of the rights is held', () => {
            permissionService.canAccessAny.and.returnValue(true);

            expect(runGuard(anyRightGuard(['a', 'b']))).toBeTrue();
            expect(permissionService.canAccessAny).toHaveBeenCalledWith(['a', 'b']);
        });

        it('redirects to the forbidden page otherwise', () => {
            permissionService.canAccessAny.and.returnValue(false);

            const result = runGuard(anyRightGuard(['a']));

            expect(result instanceof UrlTree).toBeTrue();
            expect(TestBed.inject(Router).serializeUrl(result as UrlTree)).toBe('/error/403');
        });
    });

    describe('allRightsGuard', () => {
        it('opens the route only when every right is held', () => {
            permissionService.canAccess.and.returnValue(true);

            expect(runGuard(allRightsGuard(['a', 'b']))).toBeTrue();
            expect(permissionService.canAccess).toHaveBeenCalledWith(['a', 'b']);
        });

        it('redirects to the forbidden page when a right is missing', () => {
            permissionService.canAccess.and.returnValue(false);

            const result = runGuard(allRightsGuard(['a', 'b']));

            expect(TestBed.inject(Router).serializeUrl(result as UrlTree)).toBe('/error/403');
        });
    });

    describe('ISMS route with a locked edition', () => {
        it('sends a user without ISMS rights to the forbidden page without the upgrade dialog', async () => {
            permissionService.canAccessAny.and.returnValue(false);
            const router = TestBed.inject(Router);

            await router.navigateByUrl('/isms');

            expect(router.url).toBe('/error/403');
            expect(premiumFeatureService.ensureAccess).not.toHaveBeenCalled();
        });

        it('leaves a user with ISMS rights to the license check', async () => {
            permissionService.canAccessAny.and.returnValue(true);
            const router = TestBed.inject(Router);

            const navigated = await router.navigateByUrl('/isms');

            expect(premiumFeatureService.ensureAccess).toHaveBeenCalledWith(LicenseFeature.Isms);
            expect(navigated).toBeFalse();
            expect(router.url).not.toBe('/isms');
        });
    });
});
