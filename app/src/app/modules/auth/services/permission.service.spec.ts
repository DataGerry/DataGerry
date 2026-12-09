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
import { PermissionService } from './permission.service';
import { ApiCallService } from '../../../services/api-call.service';
import { Right } from '../../../management/models/right';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('PermissionService.canAccess', () => {
    let service: PermissionService;

    function grant(...names: string[]): void {
        service.storeUserRights(names.map(name => ({ name }) as Right));
    }

    beforeEach(() => {
        service = new PermissionService({} as ApiCallService);
    });

    afterEach(() => service.clearUserRightStorage());

    it('needs every named right', () => {
        grant('base.framework.object.view');

        expect(service.canAccess(['base.framework.object.view'])).toBeTrue();
        expect(service.canAccess(['base.framework.object.view', 'base.framework.object.add'])).toBeFalse();
    });

    it('accepts a wildcard right', () => {
        grant('base.framework.*');

        expect(service.canAccess(['base.framework.object.delete'])).toBeTrue();
    });

    it('refuses an empty right list', () => {
        grant('base.*');

        expect(service.canAccess([])).toBeFalse();
    });

    it('needs every required operation once the Type answers them', () => {
        grant('base.*');

        expect(service.canAccess(['base.framework.object.add'], ['view', 'create'], ['create', 'view'])).toBeTrue();
        expect(service.canAccess(['base.framework.object.delete'], ['view', 'edit'], 'delete')).toBeFalse();
    });

    it('denies an operation when the Type answers no operations', () => {
        grant('base.*');

        expect(service.canAccess(['base.framework.object.delete'], undefined, 'delete')).toBeFalse();
    });

    it('never grants an operation without the right', () => {
        expect(service.canAccess(['base.framework.object.delete'], ['delete'], 'delete')).toBeFalse();
    });
});


describe('PermissionService.canAccessAny', () => {
    let service: PermissionService;

    function grant(...names: string[]): void {
        service.storeUserRights(names.map(name => ({ name }) as Right));
    }

    beforeEach(() => {
        service = new PermissionService({} as ApiCallService);
    });

    afterEach(() => service.clearUserRightStorage());

    it('needs only one of the named rights', () => {
        grant('base.isms.risk.view');

        expect(service.canAccessAny(['base.isms.threat.view', 'base.isms.risk.view'])).toBeTrue();
        expect(service.canAccessAny(['base.isms.threat.view', 'base.isms.report.view'])).toBeFalse();
    });

    it('accepts a wildcard right on a parent', () => {
        grant('base.isms.*');

        expect(service.canAccessAny(['base.isms.risk.view'])).toBeTrue();
    });

    it('does not let a wildcard reach a sibling area', () => {
        grant('base.isms.risk.*');

        expect(service.canAccessAny(['base.isms.riskAssessment.view'])).toBeFalse();
    });

    it('refuses an empty right list', () => {
        grant('base.*');

        expect(service.canAccessAny([])).toBeFalse();
    });
});
