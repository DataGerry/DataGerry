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
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

import { AccessDataRulesTabsService } from './services/access-data-rules-tabs.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-access-data-rules-shell',
    imports: [RouterLink, RouterLinkActive, RouterOutlet],
    changeDetection: ChangeDetectionStrategy.OnPush,
    templateUrl: './access-data-rules-shell.component.html',
    styles: [`
        .access-rules-tabs {
            margin-bottom: 1.5rem;
        }
    `]
})
export class AccessDataRulesShellComponent {
    public readonly tabs = inject(AccessDataRulesTabsService).allowedTabs();
}
