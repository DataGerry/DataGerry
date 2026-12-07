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
import { of } from 'rxjs';

import { GroupService } from 'src/app/management/services/group.service';
import { AccessGroupFilterService } from './access-group-filter.service';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('AccessGroupFilterService', () => {

    let groupService: jasmine.SpyObj<GroupService>;
    let service: AccessGroupFilterService;

    beforeEach(() => {
        groupService = jasmine.createSpyObj<GroupService>('GroupService', ['getGroups']);

        TestBed.configureTestingModule({
            providers: [AccessGroupFilterService, { provide: GroupService, useValue: groupService }]
        });
        service = TestBed.inject(AccessGroupFilterService);
    });


    it('starts without a group and keeps the picked one', () => {
        expect(service.groupId()).toBeNull();

        service.select(3);
        expect(service.groupId()).toBe(3);

        service.select(null);
        expect(service.groupId()).toBeNull();
    });


    it('loads every group as an option', () => {
        groupService.getGroups.and.returnValue(of({
            results: [{ public_id: 1, label: 'Administrator', name: 'admin' }]
        } as never));

        let options: unknown;
        service.loadGroups().subscribe(groups => options = groups);

        expect(options).toEqual([{ public_id: 1, label: 'Administrator' }]);
        expect(groupService.getGroups).toHaveBeenCalledWith(jasmine.objectContaining({ limit: 0 }));
    });


    it('copes with an empty response', () => {
        groupService.getGroups.and.returnValue(of(null as never));

        let options: unknown;
        service.loadGroups().subscribe(groups => options = groups);

        expect(options).toEqual([]);
    });
});
