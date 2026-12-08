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
import { Component, OnDestroy, OnInit, ViewChild, inject, ChangeDetectionStrategy } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';

import { ReplaySubject, finalize, takeUntil } from 'rxjs';

import { UserService } from '../../services/user.service';
import { ToastService } from '../../../layout/toast/toast.service';
import { PermissionService } from '../../../modules/auth/services/permission.service';

import { UserFormComponent } from '../components/user-form/user-form.component';
import { Group } from '../../models/group';
import { User } from '../../models/user';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ACCESS_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-user-edit',
    templateUrl: './user-edit.component.html',
    styleUrls: ['./user-edit.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class UserEditComponent implements OnInit, OnDestroy {

    // UserFormComponent for static inserting of parameters
    @ViewChild(UserFormComponent, { static: true }) userFormComponent: UserFormComponent;

    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    public user: User;

    // List of possible groups
    public groups: Array<Group> = [];

    // Groups of user while loaded
    public userGroups: Array<Group> = [];

    // List of possible auth providers
    public providers: Array<any> = [];

    public canViewAssignments = this.permissionService.hasRight(ACCESS_VIEW_RIGHT) ||
                                this.permissionService.hasExtendedRight(ACCESS_VIEW_RIGHT);

    private readonly loaderService = inject(LoaderService);
    public isLoading$ = this.loaderService.isLoading$;

/* ------------------------------------------------------------------------------------------------------------------ */
/*                                                     LIFE CYCLE                                                     */
/* ------------------------------------------------------------------------------------------------------------------ */

    constructor(
        private route: ActivatedRoute,
        private router: Router,
        private userService: UserService,
        private toastService: ToastService,
        private permissionService: PermissionService
    ) {
        this.user = this.route.snapshot.data.user as User;
        this.groups = this.route.snapshot.data.groups as Array<Group>;
        this.userGroups = this.groups.filter(group => this.user.group_ids?.includes(group.public_id));
        this.providers = this.route.snapshot.data.providers as Array<any>;
    }


    public ngOnInit(): void {
        this.userFormComponent.form.removeControl('password');
    }


    public ngOnDestroy(): void {
        this.subscriber?.next();
        this.subscriber?.complete();
    }

/* ------------------------------------------------- HELPER METHODS ------------------------------------------------- */

    /**
     * Update an existing user.
     * Sends a PUT request with the modified user data.
     * Displays a success message and navigates to the user list on success.
     * Shows an error message if the update fails.
     *
     * @param user The updated user data
     */
    public save(user: User): void {
        const editUser = { ...this.user, ...user };

        this.loaderService.show();
        this.userService.putUser(this.user.public_id, editUser)
            .pipe(
                finalize(() => this.loaderService.hide()),
                takeUntil(this.subscriber)
            )
            .subscribe({
                next: (apiUser: User) => {
                    this.toastService.success(`User ${apiUser.user_name} was updated`);
                    this.router.navigate(['/', 'management', 'users']);
                },
                error: (err) => {
                    this.toastService.error(err?.error?.message || 'The user could not be saved.');
                }
            });
    }
}