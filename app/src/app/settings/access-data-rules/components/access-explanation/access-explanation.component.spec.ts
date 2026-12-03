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
import { of, throwError } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { UserService } from 'src/app/management/services/user.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { UserExplanation } from '../../models/access-explain.model';
import { USER_VIEW_RIGHT } from '../../models/access-rights.model';
import { AccessExplainService } from '../../services/access-explain.service';
import { ScopeRoleService } from '../../services/scope-role.service';
import { AccessExplanationComponent } from './access-explanation.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const EXPLANATION: UserExplanation = {
    user: { public_id: 7, user_name: 'anna', active: true, group_ids: [2, 9] },
    object: { public_id: 41, type_id: 3, type_active: true },
    operations: [
        { operation: 'view', allowed: true, right: 'r', assignment_ids: [8], refused_fields: [], step: 'scope' },
        { operation: 'edit', allowed: false, right: 'r', assignment_ids: [], refused_fields: [], step: 'scope' }
    ],
    assignments: [{
        assignment_id: 8, group_id: 2, role_id: 4, operations: ['view'], unconditional: true, conditions: [],
        matched: true, grants_here: ['view']
    }],
    fields: [{ name: 'serial', access: 'read', set_by: [] }]
};


describe('AccessExplanationComponent', () => {

    let explain: jasmine.SpyObj<AccessExplainService>;
    let permissions: jasmine.SpyObj<PermissionService>;
    let users: jasmine.SpyObj<UserService>;
    let toast: jasmine.SpyObj<ToastService>;
    let types: jasmine.SpyObj<TypeService>;

    function create(): AccessExplanationComponent {
        const component = TestBed.createComponent(AccessExplanationComponent).componentInstance;
        component.ngOnInit();

        return component;
    }

    beforeEach(() => {
        explain = jasmine.createSpyObj<AccessExplainService>('AccessExplainService', ['explainUser']);
        permissions = jasmine.createSpyObj<PermissionService>('PermissionService', ['hasRight', 'hasExtendedRight']);
        permissions.hasRight.and.returnValue(true);
        permissions.hasExtendedRight.and.returnValue(false);
        users =jasmine.createSpyObj<UserService>('UserService', ['getUsers']);
        users.getUsers.and.returnValue(of({ results: [{ public_id: 7, user_name: 'anna' }] }) as any);
        toast = jasmine.createSpyObj<ToastService>('ToastService', ['error']);
        types = jasmine.createSpyObj<TypeService>('TypeService', ['getType']);
        types.getType.and.returnValue(of({ label: 'Laptop', fields: [{ name: 'serial', label: 'Serial number' }] }) as any);

        const groups = jasmine.createSpyObj<GroupService>('GroupService', ['getGroups']);
        groups.getGroups.and.returnValue(of({ results: [{ public_id: 2, name: 'it', label: 'IT' }] }) as any);
        const roles = jasmine.createSpyObj<ScopeRoleService>('ScopeRoleService', ['getList']);
        roles.getList.and.returnValue(throwError(() => new Error('no roles')));

        TestBed.configureTestingModule({
            imports: [AccessExplanationComponent],
            providers: [
                { provide: AccessExplainService, useValue: explain },
                { provide: PermissionService, useValue: permissions },
                { provide: UserService, useValue: users },
                { provide: GroupService, useValue: groups },
                { provide: ScopeRoleService, useValue: roles },
                { provide: ToastService, useValue: toast },
                { provide: TypeService, useValue: types },
                { provide: LoaderService, useValue: jasmine.createSpyObj('LoaderService', ['show', 'hide'], { isLoading$: of(false) }) }
            ]
        }).overrideComponent(AccessExplanationComponent, { set: { template: '', imports: [] } });
    });


    it('loads the users, and still works when the scope roles fail', () => {
        const component = create();

        expect(component.users()).toEqual([{ public_id: 7, label: 'anna' }]);
        expect(component.roleNames().size).toBe(0);
        expect(toast.error).not.toHaveBeenCalled();
    });


    it('explains only once a user and an object are picked', () => {
        explain.explainUser.and.returnValue(of(EXPLANATION));
        const component = create();

        component.onExplain();
        expect(explain.explainUser).not.toHaveBeenCalled();

        component.userControl.setValue(7);
        component.onObjectChange([41]);
        expect(component.canExplain()).toBeTrue();

        component.onExplain();

        expect(explain.explainUser).toHaveBeenCalledOnceWith(7, 41);
        expect(component.userExplanation()).toEqual(EXPLANATION);
    });


    it('answers in a sentence and labels the object and its fields from the Type', () => {
        explain.explainUser.and.returnValue(of(EXPLANATION));
        const component = create();
        component.userControl.setValue(7);
        component.onObjectChange([41]);

        component.onExplain();

        expect(types.getType).toHaveBeenCalledOnceWith(3);
        expect(component.summary()?.headline).toBe('anna may only view Laptop #41.');
        expect(component.summary()?.details).toEqual([
            'One assignment reaches this object through the user group IT.',
            'No assignment allows editing it.'
        ]);
        expect(component.path()?.groups.map(group => [group.name, group.grants])).toEqual([['IT', true], ['Group 9', false]]);
        expect(component.fieldRows()).toEqual([{ name: 'serial', label: 'Serial number', access: 'Read only', rules: '' }]);
        expect(component.userInitials()).toBe('AN');
        expect(component.allowedCount()).toBe(1);
    });


    it('still answers when the Type cannot be read', () => {
        explain.explainUser.and.returnValue(of(EXPLANATION));
        types.getType.and.returnValue(throwError(() => new Error('no type')));
        const component = create();
        component.userControl.setValue(7);
        component.onObjectChange([41]);

        component.onExplain();

        expect(component.objectLabel()).toBe('object #41');
        expect(component.fieldRows()[0].label).toBeNull();
        expect(toast.error).not.toHaveBeenCalled();
    });


    it('clears the object when the selection is cleared', () => {
        const component = create();
        component.onObjectChange([41]);

        component.onObjectChange([]);

        expect(component.objectId()).toBeNull();
    });


    it('drops the answer once the user or the object changes', () => {
        explain.explainUser.and.returnValue(of(EXPLANATION));
        const component = create();
        component.userControl.setValue(7);
        component.onObjectChange([41]);
        component.onExplain();

        component.userControl.setValue(8);
        expect(component.userExplanation()).toBeNull();

        component.onExplain();
        component.onObjectChange([42]);
        expect(component.userExplanation()).toBeNull();
        expect(component.objectLabel()).toBe('');
    });


    it('shows a plain message without the backend details when explaining fails', () => {
        explain.explainUser.and.returnValue(throwError(() => ({ error: { message: 'Traceback: internal' } })));
        const component = create();
        component.userControl.setValue(7);
        component.onObjectChange([41]);

        component.onExplain();

        expect(toast.error).toHaveBeenCalledOnceWith('The user\'s access could not be explained.');
        expect(component.canExplain()).toBeTrue();
    });


    it('loads nothing without the right to view users', () => {
        permissions.hasRight.and.callFake(right => right !== USER_VIEW_RIGHT);

        const component = create();

        expect(component.canExplainUser).toBeFalse();
        expect(users.getUsers).not.toHaveBeenCalled();
    });
});
