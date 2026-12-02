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
import { TestBed } from '@angular/core/testing';
import { NavigationEnd, Router } from '@angular/router';
import { NgbOffcanvas, NgbOffcanvasRef } from '@ng-bootstrap/ng-bootstrap';
import { EMPTY, Subject, of } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { PERSON_SYNC_EDIT_RIGHT } from 'src/app/management/models/person-sync';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { AccessDataRulesShellComponent } from './access-data-rules-shell.component';
import { AccessInfoMenuComponent } from './components/access-info-menu/access-info-menu.component';
import { AccessReportService } from './services/access-report.service';
import { ScopeCatalogueService } from './services/scope-catalogue.service';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('AccessDataRulesShellComponent', () => {

    let routerEvents: Subject<unknown>;
    let router: { url: string; events: Subject<unknown> };
    let offcanvas: jasmine.SpyObj<NgbOffcanvas>;

    function create(): AccessDataRulesShellComponent {
        return TestBed.createComponent(AccessDataRulesShellComponent).componentInstance;
    }

    function navigate(url: string): void {
        router.url = url;
        routerEvents.next(new NavigationEnd(1, url, url));
    }

    beforeEach(() => {
        routerEvents = new Subject();
        router = { url: '/settings/access-data-rules/scope-roles', events: routerEvents };
        offcanvas = jasmine.createSpyObj<NgbOffcanvas>('NgbOffcanvas', ['open']);

        const permissions = jasmine.createSpyObj<PermissionService>('PermissionService', ['hasRight', 'hasExtendedRight']);
        permissions.hasRight.and.returnValue(true);

        const reports = jasmine.createSpyObj<AccessReportService>('AccessReportService', ['hasMigrationReport']);
        reports.hasMigrationReport.and.returnValue(of(false));

        const catalogue = jasmine.createSpyObj<ScopeCatalogueService>('ScopeCatalogueService', ['getCatalogue']);
        catalogue.getCatalogue.and.returnValue(EMPTY);

        TestBed.configureTestingModule({
            imports: [AccessDataRulesShellComponent],
            providers: [
                { provide: Router, useValue: router },
                { provide: NgbOffcanvas, useValue: offcanvas },
                { provide: PermissionService, useValue: permissions },
                { provide: AccessReportService, useValue: reports },
                { provide: ScopeCatalogueService, useValue: catalogue },
                { provide: LoaderService, useValue: jasmine.createSpyObj('LoaderService', ['show', 'hide']) }
            ]
        }).overrideComponent(AccessDataRulesShellComponent, { set: { template: '', imports: [] } });
    });


    it('keeps the drawer pages out of the tab bar', () => {
        const shell = create();

        expect(shell.ruleTabs.map(tab => tab.path))
            .toEqual(['field-classes', 'field-protection', 'scope-roles', 'assignments', 'field-rules']);
        expect(shell.menuPages.map(page => page.path)).toEqual(['explanation', 'history', 'person-sync']);
    });


    it('knows when a drawer page is open', () => {
        const shell = create();
        expect(shell.currentMenuPage()).toBeNull();

        navigate('/settings/access-data-rules/history?page=2');
        expect(shell.currentMenuPage()?.path).toBe('history');

        navigate('/settings/access-data-rules/field-rules');
        expect(shell.currentMenuPage()).toBeNull();
    });


    it('opens the drawer with the allowed pages and tracks when it hides', () => {
        const hidden = new Subject<void>();
        const instance = { pages: [] as unknown[] };
        offcanvas.open.and.returnValue({ componentInstance: instance, hidden, dismiss: () => {} } as unknown as NgbOffcanvasRef);
        const shell = create();

        shell.onOpenMenu();

        expect(offcanvas.open).toHaveBeenCalledWith(AccessInfoMenuComponent, jasmine.objectContaining({ position: 'end' }));
        expect(instance.pages).toEqual(shell.menuPages);
        expect(shell.isMenuOpen()).toBeTrue();

        hidden.next();
        expect(shell.isMenuOpen()).toBeFalse();
    });


    it('shows no drawer pages the user may not open', () => {
        const permissions = TestBed.inject(PermissionService) as jasmine.SpyObj<PermissionService>;
        permissions.hasRight.and.callFake(right => right !== PERSON_SYNC_EDIT_RIGHT);

        expect(create().menuPages.map(page => page.path)).toEqual(['explanation', 'history']);
    });
});
