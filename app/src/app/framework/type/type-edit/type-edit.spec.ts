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

import { ComponentFixture, TestBed } from '@angular/core/testing';
import { TypeEditComponent } from './type-edit.component';
import { CmdbType } from '../../models/cmdb-type';
import { ActivatedRoute } from '@angular/router';
import { of } from 'rxjs';
import { CmdbMode } from '../../modes.enum';
import { TypeService } from '../../services/type.service';
import { NO_ERRORS_SCHEMA } from '@angular/core';
import { By } from '@angular/platform-browser';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { AccessReportService } from 'src/app/settings/access-data-rules/services/access-report.service';
import { GroupService } from 'src/app/management/services/group.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { TypeAccess } from 'src/app/settings/access-data-rules/models/type-access.model';

describe('TypeEditComponent', () => {
    let component: TypeEditComponent;
    let fixture: ComponentFixture<TypeEditComponent>;

    const mockTypeInstance: CmdbType = {
        public_id: 1,
        label: 'Test Type',
        name: '',
        active: false,
        selectable_as_parent: false,
        author_id: 0,
        version: '',
        creation_time: undefined,
        editor_id: 0,
        last_edit_time: undefined,
        render_meta: undefined,
        fields: [],
        has_references: () => false,
        get_reference_fields: () => [],
    };

    const mockActivatedRoute = {
        queryParams: of({ stepIndex: 2 }),
        snapshot: {
            data: {
                type: mockTypeInstance,
            },
        },
    };

    const typeAccess: TypeAccess = {
        type_id: 1,
        assignments: [{
            public_id: 4, group_id: 2, role_id: 3, scope: '*', description: '',
            role: {
                public_id: 3, name: 'Server editors', description: '', types: [1],
                operations: ['view', 'edit'], write_regular_fields: true, field_classes: []
            }
        }]
    };

    let accessReportService: jasmine.SpyObj<AccessReportService>;
    let groupService: jasmine.SpyObj<GroupService>;

    async function setUp(allowedOperations?: CmdbType['allowed_operations']): Promise<void> {
        mockActivatedRoute.snapshot.data.type = Object.assign({}, mockTypeInstance, { allowed_operations: allowedOperations });
        accessReportService = jasmine.createSpyObj<AccessReportService>('AccessReportService', ['getTypeAssignments']);
        accessReportService.getTypeAssignments.and.returnValue(of(typeAccess));
        groupService = jasmine.createSpyObj<GroupService>('GroupService', ['getGroups']);
        groupService.getGroups.and.returnValue(of({ results: [{ public_id: 2, label: 'Operations' }] } as never));

        await TestBed.configureTestingModule({
            declarations: [TypeEditComponent],
            providers: [
                { provide: TypeService, useValue: {} },
                { provide: ActivatedRoute, useValue: mockActivatedRoute },
                { provide: PermissionService, useValue: { hasRight: () => true, hasExtendedRight: () => false } },
                { provide: AccessReportService, useValue: accessReportService },
                { provide: GroupService, useValue: groupService },
                { provide: LoaderService, useValue: { isLoading$: of(false), show: () => undefined, hide: () => undefined } },
                { provide: ToastService, useValue: jasmine.createSpyObj('ToastService', ['error']) },
            ],
            schemas: [NO_ERRORS_SCHEMA],
        }).compileComponents();

        fixture = TestBed.createComponent(TypeEditComponent);
        component = fixture.componentInstance;
        fixture.detectChanges();  // Initial detection cycle
    }

    beforeEach(() => setUp());


    it('should create the component', () => {
        expect(component).toBeTruthy();
    });

    it('should set stepIndex from query params', () => {
        expect(component.stepIndex).toBe(2);
    });

    it('should initialize typeInstance from route data', () => {
        expect(component.typeInstance).toEqual(Object.assign({}, mockTypeInstance, { allowed_operations: undefined }));
    });

    it('should set mode to Edit by default', () => {
        expect(component.mode).toBe(CmdbMode.Edit);
    });

    it('should render the content header with correct title', () => {
        const compiled = fixture.nativeElement;
        expect(compiled.querySelector('cmdb-content-header').getAttribute('title')).toContain(`Edit type ${mockTypeInstance.label}`);
    });

    it('should pass correct inputs to cmdb-type-builder component', () => {
        fixture.detectChanges();  // Trigger any remaining bindings
        const typeBuilderDebugElement = fixture.debugElement.query(By.css('cmdb-type-builder'));
        expect(typeBuilderDebugElement.componentInstance.stepIndex).toBe(2);
        expect(typeBuilderDebugElement.componentInstance.typeInstance).toEqual(component.typeInstance);
        expect(typeBuilderDebugElement.componentInstance.mode).toBe(CmdbMode.Edit);
    });

    it('hides the access chip when the backend sends no allowed operations', () => {
        expect(fixture.nativeElement.querySelector('cmdb-type-access-status')).toBeNull();
    });

    it('shows the access chip when the Type carries the allowed operations', () => {
        component.allowedOperations = ['view'];
        fixture.detectChanges();

        expect(fixture.nativeElement.querySelector('cmdb-type-access-status')).not.toBeNull();
    });

    it('does not load who has access without allowed operations', () => {
        expect(accessReportService.getTypeAssignments).not.toHaveBeenCalled();
        expect(component.typeAccess()).toBeNull();
    });

    describe('with allowed operations', () => {
        beforeEach(async () => {
            TestBed.resetTestingModule();
            await setUp(['view']);
        });

        it('loads the assignments reaching the Type with their group labels', () => {
            expect(accessReportService.getTypeAssignments).toHaveBeenCalledWith(1);
            expect(component.typeAccess()).toEqual([
                { assignmentId: 4, groupLabel: 'Operations', roleName: 'Server editors', operations: 'view, edit' }
            ]);
        });
    });
});
