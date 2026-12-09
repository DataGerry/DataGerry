import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';

import { TypeAccessStatusComponent } from './type-access-status.component';
import { TypeAccessExplainModalComponent } from '../type-access-explain-modal/type-access-explain-modal.component';
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ACCESS_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';

describe('TypeAccessStatusComponent', () => {
    let fixture: ComponentFixture<TypeAccessStatusComponent>;
    let component: TypeAccessStatusComponent;
    let host: HTMLElement;
    let modalService: jasmine.SpyObj<NgbModal>;
    let modalInstance: Partial<TypeAccessExplainModalComponent>;
    let grantedRights: string[];

    function render(allowedOperations: AccessOperation[]): void {
        fixture = TestBed.createComponent(TypeAccessStatusComponent);
        component = fixture.componentInstance;
        host = fixture.nativeElement;
        fixture.componentRef.setInput('allowedOperations', allowedOperations);
        fixture.componentRef.setInput('typeId', 7);
        fixture.componentRef.setInput('typeLabel', 'Server');
        fixture.componentRef.setInput('typeActive', true);
        fixture.detectChanges();
    }

    const chip = (): HTMLButtonElement => host.querySelector('app-button button');

    beforeEach(async () => {
        grantedRights = [];
        modalInstance = {};
        modalService = jasmine.createSpyObj<NgbModal>('NgbModal', ['open']);
        modalService.open.and.returnValue({ componentInstance: modalInstance, result: Promise.resolve(), close: () => undefined } as never);

        await TestBed.configureTestingModule({
            imports: [TypeAccessStatusComponent],
            providers: [
                { provide: NgbModal, useValue: modalService },
                { provide: PermissionService, useValue: { canAccess: (rights: string[]) => rights.every(right => grantedRights.includes(right)) } }
            ]
        }).compileComponents();
    });

    describe('chip', () => {
        it('says full access when every action is allowed', () => {
            render(['view', 'create', 'edit', 'delete']);

            expect(chip().textContent).toContain('Full access');
            expect(component.summary().tone).toBe('success');
        });

        it('says view only when only viewing is allowed', () => {
            render(['view']);

            expect(chip().textContent).toContain('View only');
            expect(component.summary().tone).toBe('warning');
        });

        it('says partial access for any other mix', () => {
            render(['view', 'edit']);

            expect(chip().textContent).toContain('Partial access');
        });

        it('says no access when nothing is allowed', () => {
            render([]);

            expect(chip().textContent).toContain('No access');
            expect(component.summary().tone).toBe('neutral');
        });

        it('announces that it opens a dialog', () => {
            render(['view']);

            expect(chip().getAttribute('aria-haspopup')).toBe('dialog');
        });
    });

    describe('dialog', () => {
        it('opens the access dialog with the Type and the allowed operations', () => {
            render(['view', 'edit']);
            chip().click();

            expect(modalService.open).toHaveBeenCalledWith(TypeAccessExplainModalComponent, jasmine.anything());
            expect(modalInstance.options).toEqual({
                typeId: 7,
                typeLabel: 'Server',
                typeActive: true,
                allowedOperations: ['view', 'edit'],
                showGroups: false,
                canManageAssignments: false
            });
        });

        it('lists the user groups only with the access and group view rights', () => {
            grantedRights = [ACCESS_VIEW_RIGHT];
            render(['view']);
            chip().click();

            expect(modalInstance.options.showGroups).toBeFalse();
            expect(modalInstance.options.canManageAssignments).toBeTrue();

            grantedRights = [ACCESS_VIEW_RIGHT, 'base.user-management.group.view'];
            render(['view']);
            chip().click();

            expect(modalInstance.options.showGroups).toBeTrue();
        });
    });
});
