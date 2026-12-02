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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Directive, Input, OnChanges, TemplateRef, ViewContainerRef } from '@angular/core';

import { PermissionService } from '../services/permission.service';

import { AccessOperation } from 'src/app/core/models/access-operation.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Directive({
    selector: '[permissionLink]',
    exportAs: 'permissionLink',
    standalone: false
})
export class PermissionLinkDirective implements OnChanges {

    private rightNames: string[] = [];
    private requirements: AccessOperation | AccessOperation[];
    private allowedOperations: AccessOperation[];

    @Input('permissionLinkRequirements') set permissionLinkRequirements(requirements: AccessOperation | AccessOperation[]) {
        this.requirements = requirements;
    }

    @Input('permissionLink') set permissionLink(rightNames: string | string[]) {
        if (rightNames !== undefined) {
            this.rightNames = Array.isArray(rightNames) ? rightNames : [rightNames];
        }
    }


    /** What the caller may do with objects of the Type, as the backend answered it. */
    @Input('permissionLinkAllowed') set permissionLinkAllowed(allowedOperations: AccessOperation[]) {
        this.allowedOperations = allowedOperations;
    }


    @Input() routerLink: string = undefined;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor(
        private templateRef: TemplateRef<any>,
        private viewContainer: ViewContainerRef,
        private permissionService: PermissionService
    ) {

    }


    public ngOnChanges(): void {
        this.updateView();
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private updateView(): void {
        this.viewContainer.clear();

        if (this.permissionService.canAccess(this.rightNames, this.allowedOperations, this.requirements)) {
            this.viewContainer.createEmbeddedView(this.templateRef);
        }
    }
}
