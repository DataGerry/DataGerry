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

import { Component, EventEmitter, Input, OnChanges, OnDestroy, OnInit, Output, SimpleChanges, inject, ChangeDetectionStrategy } from '@angular/core';
import { User } from '../../../models/user';
import { UntypedFormControl, UntypedFormGroup, Validators } from '@angular/forms';
import { Group, GroupSelectOption } from '../../../models/group';
import { USER_GROUP_ID } from 'src/app/core/models/user-group.model';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { groupHoldsUnheldRight } from '../../../utils/group-rights.util';
import { takeUntil } from 'rxjs/operators';
import { ReplaySubject } from 'rxjs';
import { Right } from '../../../models/right';
import { environment } from 'src/environments/environment';

@Component({
    selector: 'cmdb-user-form',
    templateUrl: './user-form.component.html',
    styleUrls: ['./user-form.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class UserFormComponent implements OnInit, OnChanges, OnDestroy {

  public isCloudMode: boolean;

  /**
   * Component un-subscriber.
   */
  private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

  /**
   * Input if user data exists.
   */
  @Input() public user: User;

  /**
   * List of possible groups.
   */
  @Input() public groups: Array<Group> = [];

  /**
   * List of possible auth providers.
   */
  @Input() public providers: Array<any> = [];

  /**
   * User NgForm.
   */
  public form: UntypedFormGroup;

  /**
   * Output if submit was triggered.
   */
  @Output() public submit: EventEmitter<User> = new EventEmitter<User>();

  /**
   * Output if validation status was changed.
   */
  @Output() public validation: EventEmitter<string> = new EventEmitter<string>();

  @Input() cancel: boolean = true;

  /** In cloud mode the Service Portal owns the profile, so only the groups can stay editable. */
  @Input() public groupsEditableInCloud = false;

  public preview: any = undefined;

  /** The groups with those holding more than the caller greyed out; the backend refuses adding them. */
  public groupOptions: GroupSelectOption[] = [];

  private readonly permissionService = inject(PermissionService);

  constructor() {

    this.isCloudMode = environment.cloudMode;


    this.form = new UntypedFormGroup({
      user_name: new UntypedFormControl('', [Validators.required]),
      email: new UntypedFormControl('', [Validators.email]),
      password: new UntypedFormControl('', [Validators.required]),
      first_name: new UntypedFormControl(null),
      last_name: new UntypedFormControl(null),
      authenticator: new UntypedFormControl('LocalAuthenticationProvider', Validators.required),
      group_ids: new UntypedFormControl([USER_GROUP_ID], Validators.required),
      image: new UntypedFormControl(null)
    });
  }

  public ngOnInit(): void {

    if (this.isCloudMode) {
      this.form.disable();

      if (this.groupsEditableInCloud) {
        this.groupControl.enable();
      }
    }

    this.form.statusChanges.pipe(takeUntil(this.subscriber)).subscribe(status => {
      this.validation.emit(status);
    });
  }

  public get usernameControl(): UntypedFormControl {
    return this.form.get('user_name') as UntypedFormControl;
  }

  public get emailControl(): UntypedFormControl {
    return this.form.get('email') as UntypedFormControl;
  }

  public get passwordControl(): UntypedFormControl {
    return this.form.get('password') as UntypedFormControl;
  }

  public get firstNameControl() {
    return this.form.get('first_name') as UntypedFormControl;
  }

  public get lastNameControl() {
    return this.form.get('last_name') as UntypedFormControl;
  }

  public get authenticatorControl() {
    return this.form.get('authenticator') as UntypedFormControl;
  }

  public get groupControl() {
    return this.form.get('group_ids') as UntypedFormControl;
  }

  public get imageControl() {
    return this.form.get('image') as UntypedFormControl;
  }

  public previewImage(event) {
    if (event.target.files && event.target.files[0]) {
      const reader = new FileReader();
      reader.onload = (eve: ProgressEvent) => {
        this.preview = (eve.target as FileReader).result;
        this.imageControl.setValue(this.preview);
      };
      reader.readAsDataURL(event.target.files[0]);
    }
  }

  public removeImage() {
    this.imageControl.setValue(null);
    this.preview = null;
  }

  public onSubmit(): void {
    this.form.markAllAsTouched();
    if (this.form.valid) {
      this.submit.emit(this.form.value as User);
    }
  }

  /**
   * OnChange call for user form component.
   * Patches passed user data into the form.
   *
   * @param changes SimpleChanges of all input changes.
   */
  public ngOnChanges(changes: SimpleChanges): void {
    if (changes.user && changes.user.currentValue !== changes.user.previousValue) {
      this.form.patchValue(this.user);
      this.preview = this.user.image;
      this.form.markAllAsTouched();
    }

    if (changes.groups || changes.user) {
      this.buildGroupOptions();
    }
  }

  /**
   * Auto un-subscribe by component destroy.
   */
  public ngOnDestroy(): void {
    this.subscriber?.next();
    this.subscriber?.complete();
  }


  /** A group the user already holds stays selectable, since only added groups are judged. */
  private buildGroupOptions(): void {
    const heldGroupIds = new Set<number>(this.user?.group_ids ?? []);

    this.groupOptions = (this.groups ?? []).map(group => ({
      public_id: group.public_id,
      label: group.label,
      disabled: !heldGroupIds.has(group.public_id) && groupHoldsUnheldRight(group, name => this.callerHolds(name))
    }));

    if (!this.user && this.groupControl) {
      const selectableIds = new Set(this.groupOptions.filter(option => !option.disabled).map(option => option.public_id));
      const selected: number[] = this.groupControl.value ?? [];

      // The preselected User group may have been deleted on premise.
      this.groupControl.setValue(selected.filter(groupId => selectableIds.has(groupId)));
    }
  }


  private callerHolds(rightName: string): boolean {
    return this.permissionService.hasRight(rightName) || this.permissionService.hasExtendedRight(rightName);
  }
}
