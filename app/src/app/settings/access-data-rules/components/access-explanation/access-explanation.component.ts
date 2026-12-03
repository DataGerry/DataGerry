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
import { AsyncPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { catchError, finalize, forkJoin, map, of, switchMap } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { CmdbType } from 'src/app/framework/models/cmdb-type';
import { TypeService } from 'src/app/framework/services/type.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { UserService } from 'src/app/management/services/user.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { EXPLAIN_SUMMARY_ICONS, ExplainUserOption, UserExplanation } from '../../models/access-explain.model';
import { USER_VIEW_RIGHT } from '../../models/access-rights.model';
import { ScopeRole } from '../../models/scope-role.model';
import { AccessExplainService } from '../../services/access-explain.service';
import { ScopeRoleService } from '../../services/scope-role.service';
import { buildExplainPath, buildExplainSummary, buildFieldRows } from '../../utils/access-explain-path.utils';
import { initialsOf } from '../../utils/access-explain.utils';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** "Who may do what here?" for one user and one object: a plain answer, then how it was worked out. */
@Component({
    selector: 'app-access-explanation',
    imports: [AsyncPipe, CoreModule, ReactiveFormsModule],
    templateUrl: './access-explanation.component.html',
    styleUrls: ['./access-explanation.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AccessExplanationComponent implements OnInit {
    private readonly explainService = inject(AccessExplainService);
    private readonly userService = inject(UserService);
    private readonly groupService = inject(GroupService);
    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly typeService = inject(TypeService);
    private readonly permissionService = inject(PermissionService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly summaryIcons = EXPLAIN_SUMMARY_ICONS;
    public readonly canExplainUser = this.permissionService.hasRight(USER_VIEW_RIGHT)
        || this.permissionService.hasExtendedRight(USER_VIEW_RIGHT);
    /** Touch screens get the 44px button size. */
    public readonly buttonSize: ButtonSize =
        isTouchScreen() ? 'lg' : 'md';

    public readonly userControl = new FormControl<number | null>(null);
    public readonly users = signal<ExplainUserOption[]>([]);
    public readonly objectId = signal<number | null>(null);
    public readonly isExplaining = signal(false);
    public readonly userExplanation = signal<UserExplanation | null>(null);
    public readonly roleNames = signal<ReadonlyMap<number, string>>(new Map());
    /** The explained object's Type; null when it could not be read. */
    private readonly explainedType = signal<CmdbType | null>(null);
    private readonly groupNames = signal<ReadonlyMap<number, string>>(new Map());
    private readonly userId = toSignal(this.userControl.valueChanges, { initialValue: null });

    public readonly canExplain = computed(() =>
        this.userId() !== null && this.objectId() !== null && !this.isExplaining()
    );

    public readonly objectLabel = computed(() => {
        const result = this.userExplanation();
        const typeLabel = this.explainedType()?.label;

        return result ? `${typeLabel || 'object'} #${result.object.public_id}` : '';
    });

    public readonly summary = computed(() => {
        const result = this.userExplanation();

        return result ? buildExplainSummary(result, this.objectLabel(), this.groupNames()) : null;
    });

    public readonly path = computed(() => {
        const result = this.userExplanation();

        return result ? buildExplainPath(result, this.groupNames(), this.roleNames()) : null;
    });

    public readonly userInitials = computed(() => initialsOf(this.userExplanation()?.user.user_name ?? ''));

    public readonly allowedCount = computed(() =>
        this.userExplanation()?.operations.filter(operation => operation.allowed).length ?? 0
    );

    public readonly fieldRows = computed(() =>
        buildFieldRows(this.userExplanation()?.fields ?? [], this.explainedType()?.fields ?? [])
    );

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.userControl.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.clearResult());

        if (this.canExplainUser) {
            this.loadOptions();
        }
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onObjectChange(objectIds: number[]): void {
        this.objectId.set(objectIds[0] ?? null);
        this.clearResult();
    }


    /** The Type only labels the object and its fields, so the answer still shows when it cannot be read. */
    public onExplain(): void {
        const userId = this.userControl.value;
        const objectId = this.objectId();

        if (userId === null || objectId === null || this.isExplaining()) {
            return;
        }

        this.isExplaining.set(true);
        this.loaderService.show();

        this.explainService.explainUser(userId, objectId).pipe(
            switchMap(result => this.typeService.getType(result.object.type_id).pipe(
                catchError(() => of(null)),
                map(type => ({ result, type }))
            )),
            finalize(() => {
                this.loaderService.hide();
                this.isExplaining.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ result, type }) => {
                this.explainedType.set(type);
                this.userExplanation.set(result);
            },
            error: () => this.toastService.error('The user\'s access could not be explained.')
        });
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** An answer only stands beside the user and object it was given for. */
    private clearResult(): void {
        this.userExplanation.set(null);
        this.explainedType.set(null);
    }


    /** Group and role names only label the result, so a failed list falls back to ids. */
    private loadOptions(): void {
        this.loaderService.show();

        forkJoin({
            users: this.userService.getUsers({ filter: undefined, limit: 0, sort: 'user_name', order: 1, page: 1 }),
            groups: this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }).pipe(
                map(response => response.results),
                catchError(() => of([]))
            ),
            roles: this.scopeRoleService.getList({ limit: 0, sort: 'name' }).pipe(
                map(response => response.results),
                catchError(() => of<ScopeRole[]>([]))
            )
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ users, groups, roles }) => {
                this.users.set((users?.results ?? []).map(user => ({ public_id: user.public_id, label: user.user_name })));
                this.groupNames.set(new Map(groups.map(group => [group.public_id, group.label || group.name])));
                this.roleNames.set(new Map(roles.map(role => [role.public_id, role.name])));
            },
            error: () => this.toastService.error('The users could not be loaded.')
        });
    }
}
