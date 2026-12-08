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

import { Component, OnDestroy, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { Group, GroupDeleteResponse, GroupUsage } from '../../models/group';
import { USER_GROUP_ID } from 'src/app/core/models/user-group.model';
import { ActivatedRoute, Router } from '@angular/router';
import { UntypedFormControl, UntypedFormGroup, Validators } from '@angular/forms';
import { GroupService } from '../../services/group.service';
import { finalize, takeUntil } from 'rxjs/operators';
import { Observable, ReplaySubject } from 'rxjs';
import { ToastService } from '../../../layout/toast/toast.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { groupHoldsUnheldRight } from '../../utils/group-rights.util';

@Component({
    selector: 'cmdb-group-delete',
    templateUrl: './group-delete.component.html',
    styleUrls: ['./group-delete.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class GroupDeleteComponent implements OnInit, OnDestroy {

  public group: Group;
  public groups: Array<Group> = [];
  public deleteForm: UntypedFormGroup;
  public usage: GroupUsage;
  public blockedMessage = '';
  public assignmentsMessage = '';
  public deleting = false;

  private subscriber: ReplaySubject<void> = new ReplaySubject<void>();
  public isLoading$ = this.loaderService.isLoading$;


  constructor(private route: ActivatedRoute,
    private router: Router,
    private groupService: GroupService,
    private toast: ToastService,
    private loaderService: LoaderService,
    private permissionService: PermissionService) {
    this.group = this.route.snapshot.data.group as Group;
    this.groups = this.route.snapshot.data.groups as Array<Group>;

    this.deleteForm = new UntypedFormGroup({
      deleteGroupAction: new UntypedFormControl('', Validators.required),
      deleteGroupOption: new UntypedFormControl(this.defaultMoveTarget())
    });
  }

  public ngOnInit(): void {
    this.loadUsage();
  }

  /** Moving members into a group holding more than the caller is refused by the backend. */
  public isBeyondCaller(group: Group): boolean {
    return groupHoldsUnheldRight(group, name => this.permissionService.hasRight(name)
      || this.permissionService.hasExtendedRight(name));
  }

  public get soleMembers(): number {
    return this.usage?.sole_members ?? 0;
  }

  public get canDelete(): boolean {
    return !!this.usage && !this.usage.blocks_delete && this.deleteForm.valid && !this.deleting;
  }

  public delete(): void {
    if (!this.canDelete) {
      return;
    }

    this.deleting = true;
    this.loaderService.show();

    this.sendDelete().pipe(
      takeUntil(this.subscriber),
      finalize(() => {
        this.loaderService.hide();
        this.deleting = false;
      })
    ).subscribe({
      next: (response: GroupDeleteResponse) => {
        this.toast.success(this.deletedMessage(response.assignments_deleted ?? 0));
        this.router.navigate(['/', 'management', 'groups']);
      },
      error: (error) => {
        this.toast.error(error?.error?.message || 'The group could not be deleted.');
      }
    });
  }

  /**
   * Auto unsubscribe on component destroy.
   */
  public ngOnDestroy(): void {
    this.subscriber.next();
    this.subscriber.complete();
  }

  private sendDelete(): Observable<GroupDeleteResponse> {
    const action = this.soleMembers > 0 ? this.deleteForm.get('deleteGroupAction').value : null;
    const groupID = action === 'MOVE' ? this.deleteForm.get('deleteGroupOption').value : undefined;

    return this.groupService.deleteGroup(this.group.public_id, action, groupID);
  }

  /** The User group while it exists, else the first group the caller may move members into. */
  private defaultMoveTarget(): number | null {
    const targets = (this.groups ?? []).filter(group => group.public_id !== this.group?.public_id && !this.isBeyondCaller(group));

    return targets.find(group => group.public_id === USER_GROUP_ID)?.public_id ?? targets[0]?.public_id ?? null;
  }

  private loadUsage(): void {
    this.loaderService.show();
    this.groupService.getGroupUsage(this.group.public_id).pipe(
      takeUntil(this.subscriber),
      finalize(() => this.loaderService.hide())
    ).subscribe({
      next: (usage: GroupUsage) => {
        this.usage = usage;
        this.blockedMessage = this.describeBlock(usage);
        this.assignmentsMessage = this.describeAssignments(usage.assignment_ids.length);

        if (usage.sole_members === 0) {
          this.deleteForm.get('deleteGroupAction').clearValidators();
          this.deleteForm.get('deleteGroupAction').updateValueAndValidity();
        }
      },
      error: () => {
        this.toast.error('The group usage could not be loaded.');
      }
    });
  }

  private describeBlock(usage: GroupUsage): string {
    if (!usage.blocks_delete) {
      return '';
    }

    const reasons: string[] = [];

    if (usage.ldap_default_group) {
      reasons.push('It is the default group of the LDAP provider.');
    }

    if (usage.ldap_group_mappings.length) {
      reasons.push(`The LDAP group mappings name it: ${ usage.ldap_group_mappings.join(', ') }.`);
    }

    return reasons.join(' ');
  }

  private describeAssignments(count: number): string {
    return count === 1
      ? '1 assignment of this group is deleted with it.'
      : count > 1 ? `${ count } assignments of this group are deleted with it.` : '';
  }

  private deletedMessage(assignmentsDeleted: number): string {
    if (assignmentsDeleted === 1) {
      return `Group ${ this.group.label } and its assignment were deleted`;
    }

    return assignmentsDeleted > 1
      ? `Group ${ this.group.label } and its ${ assignmentsDeleted } assignments were deleted`
      : `Group ${ this.group.label } was deleted`;
  }

}
