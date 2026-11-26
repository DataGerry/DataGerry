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
import { ChangeDetectionStrategy, Component, computed, effect, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map } from 'rxjs';

import { AccessCountsService } from './services/access-counts.service';
import { AccessDataRulesTabsService } from './services/access-data-rules-tabs.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-access-data-rules-shell',
    imports: [RouterLink, RouterLinkActive, RouterOutlet],
    changeDetection: ChangeDetectionStrategy.OnPush,
    templateUrl: './access-data-rules-shell.component.html',
    styleUrls: ['./access-data-rules-shell.component.scss']
})
export class AccessDataRulesShellComponent {
    private readonly router = inject(Router);
    private readonly accessCountsService = inject(AccessCountsService);
    private readonly allowedTabs = inject(AccessDataRulesTabsService).allowedTabs();

    public readonly ruleTabs = this.allowedTabs.filter(tab => tab.countKey !== undefined);
    public readonly settingsTab = this.allowedTabs.find(tab => tab.countKey === undefined) ?? null;
    public readonly counts = this.accessCountsService.counts;

    private readonly url = toSignal(
        this.router.events.pipe(
            filter(event => event instanceof NavigationEnd),
            map(() => this.router.url)
        ),
        { initialValue: this.router.url }
    );

    public readonly isSettingsPage = computed(() =>
        this.settingsTab !== null && this.url().split(/[?#]/)[0].endsWith(`/${this.settingsTab.path}`)
    );

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        let countsRequested = false;

        // Counts load once the tabs are first shown; the Sync settings page has none.
        effect(() => {
            if (!countsRequested && this.ruleTabs.length && !this.isSettingsPage()) {
                countsRequested = true;
                this.accessCountsService.refresh();
            }
        });
    }
}
