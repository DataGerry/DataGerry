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
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { SpecialType } from 'src/app/framework/models/special-type';
import { PersonSyncService } from 'src/app/management/services/person-sync.service';
import { GroupSyncSettings } from 'src/app/management/models/person-sync';
import { GroupSyncSettingsComponent } from './group-sync-settings.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('GroupSyncSettingsComponent', () => {

    let fixture: ComponentFixture<GroupSyncSettingsComponent>;
    let personSync: jasmine.SpyObj<PersonSyncService>;
    let types: jasmine.SpyObj<TypeService>;
    let toast: jasmine.SpyObj<ToastService>;

    /** The protected form is read the way the template reads it. */
    const controls = () => (fixture.componentInstance as any).form.controls;

    const stored: GroupSyncSettings = {
        active: true,
        default_type_id: 9803,
        mappings: [{ user_group_id: 10, person_group_id: 3 }]
    };

    function setUserSync(active: boolean | null): void {
        fixture.componentRef.setInput('userSyncActive', active);
        fixture.detectChanges();
    }

    beforeEach(() => {
        personSync = jasmine.createSpyObj<PersonSyncService>('PersonSyncService', ['getGroupSync', 'updateGroupSync']);
        types = jasmine.createSpyObj<TypeService>('TypeService', ['getTypes']);
        toast = jasmine.createSpyObj<ToastService>('ToastService', ['success', 'error']);
        personSync.getGroupSync.and.returnValue(of(stored));
        types.getTypes.and.returnValue(of({ results: [{ public_id: 9803, label: 'Teams', name: 'teams' }] } as any));

        TestBed.configureTestingModule({
            imports: [GroupSyncSettingsComponent],
            providers: [
                { provide: PersonSyncService, useValue: personSync },
                { provide: TypeService, useValue: types },
                { provide: ToastService, useValue: toast },
                { provide: LoaderService, useValue: jasmine.createSpyObj('LoaderService', ['show', 'hide']) }
            ]
        }).overrideComponent(GroupSyncSettingsComponent, { set: { template: '', imports: [] } });

        fixture = TestBed.createComponent(GroupSyncSettingsComponent);
    });


    it('waits for the person sync state before reading anything', () => {
        setUserSync(null);

        expect(personSync.getGroupSync).not.toHaveBeenCalled();
        expect(controls().active.disabled).toBeTrue();
    });


    it('reads the settings and the active PERSON_GROUP Types once', () => {
        setUserSync(true);

        expect(personSync.getGroupSync).toHaveBeenCalledTimes(1);
        expect(types.getTypes).toHaveBeenCalledWith(
            jasmine.objectContaining({ filter: { special_type: SpecialType.PERSON_GROUP } }), true);
        expect(controls().active.value).toBeTrue();
        expect(controls().active.enabled).toBeTrue();
        expect(controls().default_type_id.value).toBe(9803);
    });


    it('keeps the switch off-only without a default Type', () => {
        personSync.getGroupSync.and.returnValue(of({ active: false, default_type_id: null, mappings: [] }));

        setUserSync(true);

        expect(controls().active.disabled).toBeTrue();
        expect(controls().default_type_id.enabled).toBeTrue();
    });


    it('mirrors the server switching the group sync off, without a second read', () => {
        setUserSync(true);

        setUserSync(false);

        expect(personSync.getGroupSync).toHaveBeenCalledTimes(1);
        expect(controls().active.value).toBeFalse();
        expect(controls().active.disabled).toBeTrue();
    });


    it('sends the switch together with the default Type and reports the pass', () => {
        const passes: unknown[] = [];
        const result = { active: false, default_type_id: 9803, mappings: [] };
        personSync.updateGroupSync.and.returnValue(of({ created: 0, edited: 1, left: [], result }));
        fixture.componentInstance.passCompleted.subscribe(value => passes.push(value));
        setUserSync(true);

        controls().active.setValue(false);
        fixture.detectChanges();

        expect(personSync.updateGroupSync).toHaveBeenCalledWith({ active: false, default_type_id: 9803 });
        expect(passes.length).toBe(1);
        expect(controls().active.value).toBeFalse();
    });


    it('names the person groups a pass created', () => {
        personSync.getGroupSync.and.returnValue(of({ active: false, default_type_id: 9803, mappings: [] }));
        personSync.updateGroupSync.and.returnValue(of({ created: 2, edited: 0, left: [], result: stored }));
        setUserSync(true);

        controls().active.setValue(true);
        fixture.detectChanges();

        expect(toast.success).toHaveBeenCalledWith('The group sync was updated! 2 person group(s) created.');
    });


    it('falls back to the stored state after a refusal', () => {
        const message = 'The user group sync needs a default person group Type before it can be switched on!';
        personSync.updateGroupSync.and.returnValue(throwError(() => ({ status: 400, error: { message } })));
        setUserSync(true);

        controls().default_type_id.setValue(null);
        fixture.detectChanges();

        expect(personSync.updateGroupSync).toHaveBeenCalledWith({ active: true, default_type_id: null });
        expect(toast.error).toHaveBeenCalledWith(message);
        expect(controls().default_type_id.value).toBe(9803);
    });
});
