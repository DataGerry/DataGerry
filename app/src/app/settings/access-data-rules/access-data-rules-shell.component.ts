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
import {
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    ElementRef,
    afterRenderEffect,
    computed,
    inject,
    signal,
    viewChild
} from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { NgbOffcanvas, NgbOffcanvasRef } from '@ng-bootstrap/ng-bootstrap';
import { EMPTY, catchError, filter, finalize, map } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { OnboardingTourService } from 'src/app/layout/onboarding-tour/services/onboarding-tour.service';
import { AccessInfoMenuComponent } from './components/access-info-menu/access-info-menu.component';
import { GROUP_VIEW_RIGHT } from './models/access-rights.model';
import { ACCESS_RULES_TOUR } from './models/access-rules-tour.model';
import { AssignmentGroupOption } from './models/assignment.model';
import { AccessDataRulesTabsService } from './services/access-data-rules-tabs.service';
import { AccessGroupFilterService } from './services/access-group-filter.service';
import { RuleWizardLauncherService } from './services/rule-wizard-launcher.service';
import { ScopeCatalogueService } from './services/scope-catalogue.service';
import { revealCurrentTab } from './utils/access-tabs.utils';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-access-data-rules-shell',
    imports: [CoreModule, ReactiveFormsModule, RouterLink, RouterLinkActive, RouterOutlet],
    providers: [AccessGroupFilterService],
    changeDetection: ChangeDetectionStrategy.OnPush,
    templateUrl: './access-data-rules-shell.component.html',
    styleUrls: ['./access-data-rules-shell.component.scss']
})
export class AccessDataRulesShellComponent {
    private readonly router = inject(Router);
    private readonly loaderService = inject(LoaderService);
    private readonly catalogueService = inject(ScopeCatalogueService);
    private readonly offcanvasService = inject(NgbOffcanvas);
    private readonly wizardLauncher = inject(RuleWizardLauncherService);
    private readonly groupFilterService = inject(AccessGroupFilterService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly tourService = inject(OnboardingTourService);
    private readonly allowedTabs = inject(AccessDataRulesTabsService).allowedTabs();
    private menuRef: NgbOffcanvasRef | null = null;
    private readonly tabBar = viewChild<ElementRef<HTMLElement>>('tabBar');

    public readonly ruleTabs = this.allowedTabs.filter(tab => !tab.menu);
    public readonly menuPages = this.allowedTabs.filter(tab => tab.menu);
    public readonly isMenuOpen = signal(false);
    public readonly groupOptions = signal<AssignmentGroupOption[]>([]);
    public readonly groupControl = new FormControl<number | null>(null);
    /** Listing user groups needs its own right; the backend enforces it. */
    public readonly canFilterByGroup = this.permissionService.hasRight(GROUP_VIEW_RIGHT)
        || this.permissionService.hasExtendedRight(GROUP_VIEW_RIGHT);

    /** Touch screens get the 44px button size. */
    public readonly headerButtonSize: ButtonSize =
        isTouchScreen() ? 'lg' : 'sm';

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

    public readonly canOpenWizard = computed(() => this.ruleTabs.length > 0 && !this.currentMenuPage());

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        if (this.ruleTabs.length) {
            this.preloadScopeCatalogue();
        }

        if (this.ruleTabs.length && this.canFilterByGroup) {
            this.loadGroupOptions();
        }

        this.groupControl.valueChanges.pipe(takeUntilDestroyed())
            .subscribe(groupId => this.groupFilterService.select(groupId ?? null));

        inject(DestroyRef).onDestroy(() => this.menuRef?.dismiss());

        // On a narrow screen the current tab can sit outside the scrolled tab bar.
        afterRenderEffect(() => {
            this.url();
            const tabBar = this.tabBar()?.nativeElement;

            if (tabBar) {
                revealCurrentTab(tabBar);
            }
        });
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onOpenWizard(): void {
        this.wizardLauncher.open();
    }


    public onStartGuide(): void {
        this.menuRef?.dismiss();
        this.tourService.start(ACCESS_RULES_TOUR);
    }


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


    private loadGroupOptions(): void {
        this.loaderService.show();

        this.groupFilterService.loadGroups().pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed()
        ).subscribe({
            next: groups => this.groupOptions.set(groups),
            error: () => this.toastService.error('The user groups could not be loaded.')
        });
    }
}
