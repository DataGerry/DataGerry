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
import { Injectable, inject, signal } from '@angular/core';
import { finalize, forkJoin } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { AccessCounts } from '../models/access-data-rules-tab.model';
import { AssignmentService } from './assignment.service';
import { FieldClassService } from './field-class.service';
import { ScopeRoleService } from './scope-role.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Item counts shown in the Access & Data Rules tabs. */
@Injectable({ providedIn: 'root' })
export class AccessCountsService {
    private readonly fieldClassService = inject(FieldClassService);
    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly assignmentService = inject(AssignmentService);
    private readonly loaderService = inject(LoaderService);

    private readonly countsSignal = signal<AccessCounts>({});

    public readonly counts = this.countsSignal.asReadonly();

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Counts are a convenience; a failed refresh keeps the last known ones. */
    public refresh(): void {
        this.loaderService.show();

        forkJoin({
            fieldClasses: this.fieldClassService.getList({ limit: 1 }),
            scopeRoles: this.scopeRoleService.getList({ limit: 1 }),
            assignments: this.assignmentService.getList({ limit: 1 })
        }).pipe(
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: ({ fieldClasses, scopeRoles, assignments }) => this.countsSignal.set({
                'field-classes': fieldClasses.total,
                'scope-roles': scopeRoles.total,
                'assignments': assignments.total
            }),
            error: () => undefined
        });
    }
}
