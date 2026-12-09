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
import { Component, OnDestroy, OnInit, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { finalize, ReplaySubject, takeUntil } from 'rxjs';

import { GroupService } from '../../services/group.service';
import { GroupMembersService } from '../services/group-members.service';
import { ToastService } from '../../../layout/toast/toast.service';
import { PermissionService } from '../../../modules/auth/services/permission.service';

import { Group, GroupMemberOption, GroupMembersChange, GroupSaveResult } from '../../models/group';
import { memberIdsOf, membersDiff, toMemberOption, toMembersChange } from '../utils/group-members.utils';
import { GroupFormComponent } from '../components/group-form/group-form.component';
import { Right } from '../../models/right';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ACCESS_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-group-edit',
    templateUrl: './group-edit.component.html',
    styleUrls: ['./group-edit.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class GroupEditComponent implements OnInit, OnDestroy {

    @ViewChild(GroupFormComponent, { static: true }) private groupForm: GroupFormComponent;

    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();
    /** A second submit while one is pending would send the members change twice. */
    private isSaving = false;

    public rights: Array<Right> = [];
    public group: Group;
    public isLoading$ = this.loaderService.isLoading$;

    public canViewAssignments = this.permissionService.hasRight(ACCESS_VIEW_RIGHT) ||
        this.permissionService.hasExtendedRight(ACCESS_VIEW_RIGHT);

    public canEditMembers = this.groupMembersService.canEditMembers();

    /** Null until the users are loaded, which keeps the Users field hidden. */
    public memberOptions: GroupMemberOption[] | null = null;
    public storedMemberIds: number[] = [];

    /* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor(
        private route: ActivatedRoute,
        private router: Router,
        private groupService: GroupService,
        private toastService: ToastService,
        private permissionService: PermissionService,
        private loaderService: LoaderService,
        private groupMembersService: GroupMembersService
    ) {
        this.rights = this.route.snapshot.data.rights as Array<Right>;
        this.group = this.route.snapshot.data.group as Group;
    }


    public ngOnInit(): void {
        this.groupForm.nameControl.clearAsyncValidators();
        this.groupForm.nameControl.disable();

        if (this.canEditMembers) {
            this.loadUsers();
        }
    }


    public ngOnDestroy(): void {
        this.subscriber?.next();
        this.subscriber?.complete();
    }

    /* ------------------------------------------------ HELPER FUNCTIONS ------------------------------------------------ */

    /** Group and members are saved all or nothing; a refused user keeps the page open with nothing saved. */
    public edit(group: Group): void {
        if (this.groupForm.form.invalid || this.isSaving) {
            return;
        }

        const editGroup = Object.assign(this.group, group);

        this.isSaving = true;
        this.loaderService.show();
        this.groupService.putGroup(this.group.public_id, editGroup, this.membersChange()).pipe(
            takeUntil(this.subscriber),
            finalize(() => {
                this.isSaving = false;
                this.loaderService.hide();
            })
        ).subscribe({
            next: (result: GroupSaveResult) => {
                this.toastService.success(`Group ${result.group.label} was updated!`);
                this.groupMembersService.reportChange(result.members, this.memberOptions ?? []);
                this.router.navigate(['/', 'management', 'groups']);
            },
            error: (error) => {
                this.toastService.error(error?.error?.message || 'The group could not be updated.');
            }
        });
    }

    /* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadUsers(): void {
        this.loaderService.show();
        this.groupMembersService.loadUsers().pipe(
            takeUntil(this.subscriber),
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: (users) => {
                this.storedMemberIds = memberIdsOf(users, this.group.public_id);
                this.memberOptions = users.map(toMemberOption);
            },
            error: () => this.toastService.error('The users could not be loaded.')
        });
    }


    private membersChange(): GroupMembersChange | undefined {
        if (!this.memberOptions) {
            return undefined;
        }

        return toMembersChange(membersDiff(this.storedMemberIds, this.groupForm.membersControl.value));
    }
}
