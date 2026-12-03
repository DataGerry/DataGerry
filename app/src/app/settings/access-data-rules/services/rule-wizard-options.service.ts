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
import { Observable, catchError, forkJoin, map, of } from 'rxjs';

import { UserService } from 'src/app/management/services/user.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { USER_VIEW_RIGHT } from '../models/access-rights.model';
import { AssignmentGroupOption } from '../models/assignment.model';
import { RuleWizardLoadedOptions } from '../models/rule-wizard.model';
import { AccessTypeOptionsService } from './access-type-options.service';
import { FieldClassService } from './field-class.service';
import { ScopeCatalogueService } from './scope-catalogue.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Member counts cost one request per group, so larger setups skip them. */
const MAX_COUNTED_GROUPS = 50;

/** Loads what the rule wizard needs once it opens. */
@Injectable({ providedIn: 'root' })
export class RuleWizardOptionsService {
    private readonly catalogueService = inject(ScopeCatalogueService);
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly userService = inject(UserService);
    private readonly permissionService = inject(PermissionService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public load(groups: AssignmentGroupOption[]): Observable<RuleWizardLoadedOptions> {
        return forkJoin({
            catalogue: this.catalogueService.getCatalogue(),
            typeFields: this.typeOptionsService.getTypeFields(),
            fieldClasses: this.fieldClassService.getList({ limit: 0, sort: 'label' }).pipe(map(response => response.results)),
            memberCounts: this.countMembers(groups)
        });
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** A HEAD request returns only the total; a failed count stays unknown. */
    private countMembers(groups: AssignmentGroupOption[]): Observable<ReadonlyMap<number, number>> {
        const canViewUsers = this.permissionService.hasRight(USER_VIEW_RIGHT)
            || this.permissionService.hasExtendedRight(USER_VIEW_RIGHT);

        if (!canViewUsers || !groups.length || groups.length > MAX_COUNTED_GROUPS) {
            return of(new Map());
        }

        return forkJoin(groups.map(group => this.userService.countUsers({ group_ids: group.public_id }).pipe(
            map(count => [group.public_id, count] as [number, number]),
            catchError(() => of(null))
        ))).pipe(
            map(entries => new Map(entries.filter((entry): entry is [number, number] => entry !== null)))
        );
    }
}
