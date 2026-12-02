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
import { DOCUMENT } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { NgbOffcanvas, NgbOffcanvasRef } from '@ng-bootstrap/ng-bootstrap';
import { EMPTY, Observable, catchError, filter, finalize, map, of } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { AccessInfoMenuComponent } from './components/access-info-menu/access-info-menu.component';
import { AccessDataRulesTab, MIGRATION_TAB } from './models/access-data-rules-tab.model';
import { AccessDataRulesTabsService } from './services/access-data-rules-tabs.service';
import { AccessReportService } from './services/access-report.service';
import { ScopeCatalogueService } from './services/scope-catalogue.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-access-data-rules-shell',
    imports: [CoreModule, RouterLink, RouterLinkActive, RouterOutlet],
    changeDetection: ChangeDetectionStrategy.OnPush,
    templateUrl: './access-data-rules-shell.component.html',
    styleUrls: ['./access-data-rules-shell.component.scss']
})
export class AccessDataRulesShellComponent {
    private readonly router = inject(Router);
    private readonly loaderService = inject(LoaderService);
    private readonly accessReportService = inject(AccessReportService);
    private readonly catalogueService = inject(ScopeCatalogueService);
    private readonly offcanvasService = inject(NgbOffcanvas);
    private readonly allowedTabs = inject(AccessDataRulesTabsService).allowedTabs();
    private menuRef: NgbOffcanvasRef | null = null;

    public readonly ruleTabs = this.allowedTabs.filter(tab => !tab.menu);
    public readonly menuPages = this.allowedTabs.filter(tab => tab.menu);
    public readonly isMenuOpen = signal(false);

    /** Touch screens get the 44px button size. */
    public readonly menuButtonSize: ButtonSize =
        inject(DOCUMENT).defaultView?.matchMedia('(pointer: coarse)').matches ? 'lg' : 'sm';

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

    /** The drawer page in the outlet, or null on an access rule tab. */
    public readonly currentMenuPage = computed(() => {
        const path = this.url().split(/[?#]/)[0];

        return this.menuPages.find(page => path.endsWith(`/${page.path}`)) ?? null;
    });

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        if (this.ruleTabs.length) {
            this.preloadScopeCatalogue();
        }

        inject(DestroyRef).onDestroy(() => this.menuRef?.dismiss());
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onOpenMenu(): void {
        this.menuRef = this.offcanvasService.open(AccessInfoMenuComponent, {
            position: 'end',
            ariaLabelledBy: 'access-info-menu-title',
            // Locking page scroll hides the scrollbar and shifts the page as the drawer slides in.
            scroll: true
        });
        this.menuRef.componentInstance.pages = this.menuPages;
        this.isMenuOpen.set(true);

        this.menuRef.hidden.subscribe(() => {
            this.menuRef = null;
            this.isMenuOpen.set(false);
        });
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
