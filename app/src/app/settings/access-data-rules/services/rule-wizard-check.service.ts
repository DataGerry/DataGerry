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
import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, Injectable, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subscription, finalize } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { SimulationState } from '../models/assignment-simulation.model';
import { RuleCheckState } from '../models/rule-wizard.model';
import { ruleCheckKey } from '../utils/rule-wizard-form.utils';
import { AccessRuleService } from './access-rule.service';
import { RuleWizardStateService } from './rule-wizard-state.service';
/* ------------------------------------------------------------------------------------------------------------------ */

const IDLE_CHECK: RuleCheckState = { status: 'idle', result: null, requestKey: '', error: '' };

/** Asks the backend what the rule would grant; a save needs a check of the same rule. */
@Injectable()
export class RuleWizardCheckService {
    private readonly state = inject(RuleWizardStateService);
    private readonly ruleService = inject(AccessRuleService);
    private readonly loaderService = inject(LoaderService);
    private readonly destroyRef = inject(DestroyRef);
    private subscription?: Subscription;

    public readonly current = signal<RuleCheckState>(IDLE_CHECK);

    /** The check answers in the simulation's shape, so the assignment preview shows it. */
    public readonly simulationState = computed<SimulationState>(() => {
        const check = this.current();

        return {
            status: check.status === 'checking' ? 'counting' : check.status,
            result: check.result?.simulation ?? null,
            requestKey: check.requestKey,
            error: check.error
        };
    });

    public readonly reusedRoleName = computed(() => {
        const roleId = this.current().result?.reused_role_id;

        if (roleId == null) {
            return '';
        }

        return this.state.scopeRoles().find(role => role.public_id === roleId)?.name ?? `Scope role ${roleId}`;
    });

    /** Why the save is refused before it is sent; empty when it may be tried. */
    public readonly saveBlockedReason = computed(() => {
        const { canSave, canCreateRole } = this.state.permissions();

        if (!canSave) {
            return 'You may check this rule, but not save it.';
        }

        const result = this.current().result;

        return result && !result.role_reused && !canCreateRole
            ? 'This rule needs a new scope role, which you may not create. Match the Types, operations and fields '
                + 'of an existing role to save it.'
            : '';
    });

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Skips the call when the same rule was already checked, or while the role name is missing. */
    public run(): void {
        const roleName = this.state.form.controls.role_name;

        if (roleName.invalid) {
            roleName.markAsTouched();
            this.subscription?.unsubscribe();
            this.current.set(IDLE_CHECK);
            return;
        }

        const request = this.state.buildRequest();

        if (!request) {
            this.current.set({ ...IDLE_CHECK, status: 'invalid', error: 'Complete the earlier steps first.' });
            return;
        }

        const requestKey = ruleCheckKey(request);
        const previous = this.current();

        if (previous.requestKey === requestKey && previous.status !== 'failed') {
            return;
        }

        this.subscription?.unsubscribe();
        this.current.set({ status: 'checking', result: null, requestKey, error: '' });
        this.loaderService.show();

        this.subscription = this.ruleService.checkRule(request).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: result => this.current.set({ status: 'done', result, requestKey, error: '' }),
            error: error => {
                const message = error instanceof HttpErrorResponse && typeof error.error?.message === 'string'
                    ? error.error.message
                    : '';

                this.current.set(error instanceof HttpErrorResponse && error.status === 400 && message
                    ? { status: 'invalid', result: null, requestKey, error: message }
                    : { status: 'failed', result: null, requestKey, error: 'The rule could not be checked.' });
            }
        });
    }


    public retry(): void {
        this.current.set(IDLE_CHECK);
        this.run();
    }


    public isCurrent(): boolean {
        const request = this.state.buildRequest();
        const check = this.current();

        return request !== null && check.status === 'done' && check.requestKey === ruleCheckKey(request);
    }
}
