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
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { EMPTY, Observable, catchError, filter, finalize, map, of } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { AccessDataRulesTab, MIGRATION_TAB } from './models/access-data-rules-tab.model';
import { AccessDataRulesTabsService } from './services/access-data-rules-tabs.service';
import { AccessReportService } from './services/access-report.service';
import { ScopeCatalogueService } from './services/scope-catalogue.service';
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
    private readonly loaderService = inject(LoaderService);
    private readonly accessReportService = inject(AccessReportService);
    private readonly catalogueService = inject(ScopeCatalogueService);
    private readonly allowedTabs = inject(AccessDataRulesTabsService).allowedTabs();

    public readonly ruleTabs = this.allowedTabs.filter(tab => tab.step !== undefined);
    public readonly settingsTab = this.allowedTabs.find(tab => tab.step === undefined) ?? null;

    /** The tab page in the outlet holds the loading popup. */
    public readonly migrationTab = toSignal(
        this.ruleTabs.length ? this.probeMigrationTab() : of(null),
        { initialValue: null }
    );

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
        if (this.ruleTabs.length) {
            this.preloadScopeCatalogue();
        }
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** Cached for the session; on failure the assignment dialog loads it again and reports the error. */
    private preloadScopeCatalogue(): void {
        this.loaderService.show();

        this.catalogueService.getCatalogue().pipe(
            catchError(() => EMPTY),
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed()
        ).subscribe();
    }


    private probeMigrationTab(): Observable<AccessDataRulesTab | null> {
        this.loaderService.show();

        return this.accessReportService.hasMigrationReport().pipe(
            map(hasReport => (hasReport ? MIGRATION_TAB : null)),
            finalize(() => this.loaderService.hide())
        );
    }
}
