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
import { Injectable, inject } from '@angular/core';
import { Subject, finalize } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ASSIGNMENT_DELEGATE_RIGHT, ASSIGNMENT_EDIT_RIGHT, SCOPE_ROLE_EDIT_RIGHT } from '../models/access-rights.model';
import { AssignmentDialogService } from './assignment-dialog.service';
/* ------------------------------------------------------------------------------------------------------------------ */

const OPTIONS_ERROR = 'The user groups and scope roles could not be loaded.';

/** Opens the rule wizard from any access rule tab and tells the open tab when a rule was saved. */
@Injectable({ providedIn: 'root' })
export class RuleWizardLauncherService {
    private readonly dialogService = inject(AssignmentDialogService);
    private readonly permissionService = inject(PermissionService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly savedSubject = new Subject<void>();

    /** Emits after the wizard saved a scope role and its assignment. */
    public readonly saved$ = this.savedSubject.asObservable();

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public open(): void {
        const canEditAll = this.hasRight(ASSIGNMENT_EDIT_RIGHT);
        const isDelegate = !canEditAll && this.hasRight(ASSIGNMENT_DELEGATE_RIGHT);
        const permissions = {
            canSave: canEditAll || isDelegate,
            canCreateRole: canEditAll && this.hasRight(SCOPE_ROLE_EDIT_RIGHT)
        };

        this.loaderService.show();

        this.dialogService.loadOptions(isDelegate).pipe(
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: options => this.dialogService.openRuleWizard(options, permissions).then(saved => {
                if (saved) {
                    this.savedSubject.next();
                }
            }),
            error: error => this.toastService.error(error?.error?.message || OPTIONS_ERROR)
        });
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private hasRight(right: string): boolean {
        return this.permissionService.hasRight(right) || this.permissionService.hasExtendedRight(right);
    }
}
