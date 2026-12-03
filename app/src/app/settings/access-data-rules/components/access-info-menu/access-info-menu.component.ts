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
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { NgbActiveOffcanvas } from '@ng-bootstrap/ng-bootstrap';

import { DgModalComponent } from 'src/app/core/components/modal/dg-modal.component';
import { ACCESS_DATA_RULES_URL, AccessDataRulesTab } from '../../models/access-data-rules-tab.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The Info & settings drawer: links to the Access & Data Rules pages outside the tab bar. */
@Component({
    selector: 'app-access-info-menu',
    imports: [DgModalComponent, RouterLink, RouterLinkActive],
    templateUrl: './access-info-menu.component.html',
    styleUrls: ['./access-info-menu.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AccessInfoMenuComponent {
    /** Set before open. */
    public pages: AccessDataRulesTab[] = [];

    public readonly activeOffcanvas = inject(NgbActiveOffcanvas);
    public readonly baseUrl = ACCESS_DATA_RULES_URL;
}
