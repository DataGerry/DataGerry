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

import { Component, OnDestroy, inject } from '@angular/core';
import { CmdbType } from '../../models/cmdb-type';
import { ActivatedRoute } from '@angular/router';
import { CmdbMode } from '../../modes.enum';
import { TypeService } from '../../services/type.service';
import { LocationFieldDeletionService } from '../services/location-field-deletion.service';
import { PortsUsageService } from '../services/ports-usage.service';
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ACCESS_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';

/** Basic information, Content and Meta. */
const LAST_STEP_INDEX = 2;

@Component({
    selector: 'cmdb-type-edit',
    templateUrl: './type-edit.component.html',
    styleUrls: ['./type-edit.component.scss'],
    standalone: false
})
export class TypeEditComponent implements OnDestroy {

  /**
   * Type instance.
   */
  public typeInstance: CmdbType;

  /**
   * Render mode.
   */
  public mode: number = CmdbMode.Edit;

  /**
   * Start wizard index.
   */
  public stepIndex: number = 1;

  private readonly permissionService = inject(PermissionService);

  /** Missing from an older backend, which hides the access chip. */
  public allowedOperations: AccessOperation[] | null = null;

  public readonly canViewAccess = this.permissionService.hasRight(ACCESS_VIEW_RIGHT)
    || this.permissionService.hasExtendedRight(ACCESS_VIEW_RIGHT);

  constructor(
    private typeService: TypeService,
    private route: ActivatedRoute,
    private locationFieldDeletion: LocationFieldDeletionService,
    private portsUsage: PortsUsageService,
  ) {
    this.route.queryParams.subscribe(params => {
      const stepIndex = Number(params.stepIndex);
      // Old links may still point at the removed ACL step.
      this.stepIndex = Number.isInteger(stepIndex) && stepIndex >= 0 && stepIndex <= LAST_STEP_INDEX ? stepIndex : 0;
    });
    this.typeInstance = this.route.snapshot.data.type as CmdbType;
    this.allowedOperations = Array.isArray(this.typeInstance?.allowed_operations) ? this.typeInstance.allowed_operations : null;
    this.locationFieldDeletion.prime(this.typeInstance);
    this.portsUsage.prime(this.typeInstance);
  }

  ngOnDestroy(): void {
    this.locationFieldDeletion.clear();
    this.portsUsage.clear();
  }

}
