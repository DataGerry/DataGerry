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

import { Component, inject, Input, OnChanges, ChangeDetectorRef, ChangeDetectionStrategy } from '@angular/core';

import { RenderResult } from '../../../models/cmdb-render';
import { LicenseFeature } from 'src/app/settings/license-management/models/license.model';
import { PremiumFeatureService } from 'src/app/settings/license-management/premium-feature/premium-feature.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { RISK_ASSESSMENT_RIGHTS } from 'src/app/toolbox/isms/utils/isms-rights.utils';

const LOG_VIEW_RIGHT = 'base.framework.log.view';
const RELATION_LOG_VIEW_RIGHT = 'base.framework.objectRelationLog.view';

/** The tabs the footer card can show. */
type ObjectFooterTab =
  | 'risk-assessments'
  | 'references'
  | 'logs'
  | 'relation-logs'
  | 'summaries'
  | 'metadata'
  | 'qr';

@Component({
  selector: 'cmdb-object-footer',
  templateUrl: './object-footer.component.html',
  styleUrls: ['./object-footer.component.scss'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class ObjectFooterComponent implements OnChanges {

  private readonly premiumFeatureService = inject(PremiumFeatureService);
  private readonly permissionService = inject(PermissionService);

  public objectID: number;
  public readonly LicenseFeature = LicenseFeature;

  public readonly canViewRiskAssessments = this.hasRight(RISK_ASSESSMENT_RIGHTS.view);
  public readonly canViewLogs = this.hasRight(LOG_VIEW_RIGHT);
  public readonly canViewRelationLogs = this.hasRight(RELATION_LOG_VIEW_RIGHT);

  public activeTab: ObjectFooterTab = this.canViewRiskAssessments ? 'risk-assessments' : 'references';

  /** Tab panes mount on first activation so unopened tabs never fire their API calls. */
  private readonly mountedTabs = new Set<ObjectFooterTab>([this.activeTab]);

  private rr: RenderResult;

  /** Risk Assessments belong to ISMS; locked editions see a "Pro" placeholder instead of the list. */
  public get ismsAvailable(): boolean {
    return this.premiumFeatureService.isAvailable(LicenseFeature.Isms);
  }

  @Input('renderResult')
  public set renderResult(rr) {
    if (rr !== undefined) {
      this.rr = rr;
      this.setObjectID(rr.object_information.object_id);
    }
  }

  public get renderResult() {
    return this.rr;
  }

  private readonly changesRef = inject(ChangeDetectorRef);

  public ngOnChanges(): void {
    this.setObjectID(this.renderResult.object_information.object_id);
    this.changesRef.markForCheck();
  }

  /* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

  public selectTab(tab: ObjectFooterTab): void {
    this.activeTab = tab;
    this.mountedTabs.add(tab);
  }

  /* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

  public isTabMounted(tab: ObjectFooterTab): boolean {
    return this.mountedTabs.has(tab);
  }

  /* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

  private hasRight(right: string): boolean {
    return this.permissionService.hasRight(right) || this.permissionService.hasExtendedRight(right);
  }

  /** A different object invalidates what the previously opened tabs loaded. */
  private setObjectID(objectID: number): void {
    if (this.objectID !== objectID) {
      this.mountedTabs.clear();
      this.mountedTabs.add(this.activeTab);
    }

    this.objectID = objectID;
  }
}
