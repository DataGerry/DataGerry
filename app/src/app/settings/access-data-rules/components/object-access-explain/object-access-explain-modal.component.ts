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
import { DOCUMENT, NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { catchError, finalize, forkJoin, map, of } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { ACCESS_OPERATION_LABELS } from 'src/app/core/models/access-operation.model';
import { FIELD_ACCESS_LABELS } from 'src/app/core/models/field-access.model';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { UserService } from 'src/app/management/services/user.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import {
    AssignmentExplanation,
    ConditionExplanation,
    ExplainDetail,
    ExplainTone,
    ExplainUserOption,
    FieldRuleRef,
    GroupExplanation,
    ObjectExplanation,
    UserExplanation
} from '../../models/access-explain.model';
import { USER_VIEW_RIGHT } from '../../models/access-rights.model';
import { ScopeRole } from '../../models/scope-role.model';
import { AccessExplainService } from '../../services/access-explain.service';
import { ScopeRoleService } from '../../services/scope-role.service';
import { buildExplainDetail, buildGroupItems, initialsOf } from '../../utils/access-explain.utils';
import { describeScope } from '../../utils/scope-condition.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** "Who may do what here?": a list of user groups beside the selected group's access, or one explained user's. */
@Component({
    selector: 'app-object-access-explain-modal',
    imports: [CoreModule, NgTemplateOutlet, ReactiveFormsModule],
    templateUrl: './object-access-explain-modal.component.html',
    styleUrls: ['./object-access-explain-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ObjectAccessExplainModalComponent implements OnInit {
    /** Set before open. */
    public objectId: number;

    public readonly activeModal = inject(NgbActiveModal);
    private readonly explainService = inject(AccessExplainService);
    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly userService = inject(UserService);
    private readonly permissionService = inject(PermissionService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly canExplainUser = this.permissionService.hasRight(USER_VIEW_RIGHT)
        || this.permissionService.hasExtendedRight(USER_VIEW_RIGHT);
    /** Touch screens get the 44px button size. */
    public readonly buttonSize: ButtonSize =
        inject(DOCUMENT).defaultView?.matchMedia('(pointer: coarse)').matches ? 'lg' : 'md';
    public readonly operationLabels = ACCESS_OPERATION_LABELS;
    public readonly fieldAccessLabels = FIELD_ACCESS_LABELS;

    public readonly explanation = signal<ObjectExplanation | null>(null);
    public readonly loadFailed = signal(false);
    public readonly users = signal<ExplainUserOption[]>([]);
    public readonly userExplanation = signal<UserExplanation | null>(null);
    public readonly isExplainingUser = signal(false);
    public readonly userControl = new FormControl<number | null>(null);

    /** The detail pane shows the explained user until a group is picked again. */
    public readonly showsUser = signal(false);
    private readonly selectedGroupId = signal<number | null>(null);
    private readonly roleNames = signal<ReadonlyMap<number, string>>(new Map());
    private groupNames = new Map<number, string>();

    public readonly groupItems = computed(() => buildGroupItems(this.explanation()?.groups ?? []));

    public readonly selectedGroup = computed<GroupExplanation | null>(() => {
        const groups = this.explanation()?.groups ?? [];

        return groups.find(group => group.group_id === this.selectedGroupId()) ?? groups[0] ?? null;
    });

    public readonly selectedGroupInitials = computed(() => initialsOf(this.selectedGroup()?.name ?? ''));

    public readonly groupDetail = computed<ExplainDetail | null>(() => {
        const group = this.selectedGroup();

        return group ? buildExplainDetail(group.operations, group.assignments, this.roleNames()) : null;
    });

    public readonly userDetail = computed<ExplainDetail | null>(() => {
        const result = this.userExplanation();

        return result ? buildExplainDetail(result.operations, result.assignments, this.roleNames()) : null;
    });

    public readonly userInitials = computed(() => initialsOf(this.userExplanation()?.user.user_name ?? ''));

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.loadExplanation();

        if (this.canExplainUser) {
            this.loadUsers();
        }
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onSelectGroup(groupId: number): void {
        this.selectedGroupId.set(groupId);
        this.showsUser.set(false);
    }


    public onExplainUser(): void {
        const userId = this.userControl.value;

        if (userId === null || this.isExplainingUser()) {
            return;
        }

        this.isExplainingUser.set(true);
        this.loaderService.show();

        this.explainService.explainUser(userId, this.objectId).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isExplainingUser.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: result => {
                this.userExplanation.set(result);
                this.showsUser.set(true);
            },
            error: error => this.toastService.error(error?.error?.message || 'The user\'s access could not be explained.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public isGroupShown(groupId: number): boolean {
        return !this.showsUser() && this.selectedGroup()?.group_id === groupId;
    }


    public conditionTone(condition: ConditionExplanation): ExplainTone {
        if (condition.met === null) {
            return 'depends';
        }

        return condition.met ? 'allowed' : 'denied';
    }


    public conditionStatus(condition: ConditionExplanation): string {
        if (condition.met === null) {
            return 'Depends on the user';
        }

        return condition.met ? 'Met' : 'Not met';
    }


    public conditionText(condition: ConditionExplanation): string {
        return describeScope([condition.condition]);
    }


    public roleName(assignment: AssignmentExplanation): string {
        return this.roleNames().get(assignment.role_id) ?? `Scope role ${assignment.role_id}`;
    }


    public grantsText(assignment: AssignmentExplanation): string {
        return assignment.grants_here.map(operation => this.operationLabels[operation]).join(', ') || 'Nothing';
    }


    public groupNamesOf(groupIds: number[]): string {
        return groupIds.map(groupId => this.groupNames.get(groupId) ?? `Group ${groupId}`).join(', ') || 'None';
    }


    public ruleNames(rules: FieldRuleRef[]): string {
        return rules.map(rule => rule.rule_name).join(', ');
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** Role names only label the assignments, so a failed role list falls back to ids. */
    private loadExplanation(): void {
        this.loaderService.show();

        forkJoin({
            explanation: this.explainService.explainObject(this.objectId),
            roles: this.scopeRoleService.getList({ limit: 0, sort: 'name' }).pipe(
                map(response => response.results),
                catchError(() => of<ScopeRole[]>([]))
            )
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ explanation, roles }) => {
                this.roleNames.set(new Map(roles.map(role => [role.public_id, role.name])));
                this.groupNames = new Map(explanation.groups.map(group => [group.group_id, group.name]));
                this.explanation.set(explanation);
            },
            error: error => {
                this.loadFailed.set(true);
                this.toastService.error(error?.error?.message || 'The access to this object could not be explained.');
            }
        });
    }


    private loadUsers(): void {
        this.loaderService.show();

        this.userService.getUsers({ filter: undefined, limit: 0, sort: 'user_name', order: 1, page: 1 }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => this.users.set((response?.results ?? []).map(user => ({
                public_id: user.public_id,
                label: user.user_name
            }))),
            error: error => this.toastService.error(error?.error?.message || 'The users could not be loaded.')
        });
    }
}
