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

import { Component, OnDestroy, OnInit, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { GroupService } from '../../services/group.service';
import { GroupMembersService } from '../services/group-members.service';
import { ActivatedRoute, Router } from '@angular/router';
import { Right } from '../../models/right';
import { Group, GroupMemberOption, GroupMembersChange, GroupSaveResult } from '../../models/group';
import { toMemberOption, toMembersChange } from '../utils/group-members.utils';
import { GroupFormComponent } from '../components/group-form/group-form.component';
import { finalize, takeUntil } from 'rxjs/operators';
import { ReplaySubject } from 'rxjs';
import { ToastService } from '../../../layout/toast/toast.service';
import { LoaderService } from 'src/app/core/services/loader.service';

@Component({
    selector: 'cmdb-group-add',
    templateUrl: './group-add.component.html',
    styleUrls: ['./group-add.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class GroupAddComponent implements OnInit, OnDestroy {

  @ViewChild(GroupFormComponent, { static: true }) private groupForm: GroupFormComponent;

  public rights: Array<Right> = [];
  public valid: boolean = false;
  /** A second submit while one is pending would create the group twice. */
  private isSaving = false;
  private subscriber: ReplaySubject<void> = new ReplaySubject<void>();
  public isLoading$ = this.loaderService.isLoading$;

  public canEditMembers = this.groupMembersService.canEditMembers();

  /** Null until the users are loaded, which keeps the Users field hidden. */
  public memberOptions: GroupMemberOption[] | null = null;

  constructor(private route: ActivatedRoute,
              private router: Router, private toastService: ToastService,
              private groupService: GroupService,
              private loaderService: LoaderService,
              private groupMembersService: GroupMembersService) {
    this.rights = this.route.snapshot.data.rights as Array<Right>;
  }

  public ngOnInit(): void {
    if (this.canEditMembers) {
      this.loadUsers();
    }
  }

  /**
   * Call group api call.
   * @param group data
   */
  public save(group: Group) {
    if (this.valid && !this.isSaving) {
      this.isSaving = true;
      this.loaderService.show();
      this.groupService.postGroup(group, this.membersChange())
        .pipe(
          takeUntil(this.subscriber),
          finalize(() => {
            this.isSaving = false;
            this.loaderService.hide();
          })
        )
        .subscribe({
          next: (result: GroupSaveResult) => {
            this.toastService.success(`Group ${result.group.label} was added!`);
            this.groupMembersService.reportChange(result.members, this.memberOptions ?? []);
            this.router.navigate(['/', 'management', 'groups']);
          },
          error: (error) => {
            this.toastService.error(error?.error?.message || 'The group could not be added.');
          }
        }
        );
    }
  }

  /**
   * Auto unsubscribe on component destroy.
   */
  public ngOnDestroy(): void {
    this.subscriber?.next();
    this.subscriber?.complete();
  }

  private loadUsers(): void {
    this.loaderService.show();
    this.groupMembersService.loadUsers()
      .pipe(takeUntil(this.subscriber), finalize(() => this.loaderService.hide()))
      .subscribe({
        next: (users) => this.memberOptions = users.map(toMemberOption),
        error: () => this.toastService.error('The users could not be loaded.')
      });
  }

  /** A new group has no users to remove, so only the selection is added. */
  private membersChange(): GroupMembersChange | undefined {
    if (!this.memberOptions) {
      return undefined;
    }

    return toMembersChange({ add: this.groupForm.membersControl.value });
  }

}
