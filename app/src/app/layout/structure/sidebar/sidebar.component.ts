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
import { AfterViewInit, ChangeDetectorRef, Component, ElementRef, OnDestroy, OnInit, Renderer2, RendererStyleFlags2, ChangeDetectionStrategy, inject } from '@angular/core';
import { UntypedFormControl } from '@angular/forms';

import { ReplaySubject, Subscription, takeUntil } from 'rxjs';

import { TypeService } from '../../../framework/services/type.service';
import { SidebarService } from '../../services/sidebar.service';
import { UserService } from '../../../management/services/user.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';

import { User } from '../../../management/models/user';
import { CmdbCategoryTree } from '../../../framework/models/cmdb-category';
import { CmdbType } from '../../../framework/models/cmdb-type';
import { APIGetMultiResponse } from '../../../services/models/api-response';
import { CollectionParameters } from '../../../services/models/api-parameter';
import { LicenseFeature } from 'src/app/settings/license-management/models/license.model';
import { PremiumFeatureService } from 'src/app/settings/license-management/premium-feature/premium-feature.service';
import { IPAM_VIEW_RIGHT } from './ipam-tree/models/ipam-tree.types';
/* ------------------------------------------------------------------------------------------------------------------ */

// Persists the user's collapsed-rail preference across reloads and layout re-renders.
const SIDEBAR_COLLAPSED_STORAGE_KEY = 'dg-sidebar-collapsed';

// Published on :root so fixed overlays (sticky object action bars) can offset by the live sidebar width.
const SIDEBAR_WIDTH_CSS_VARIABLE = '--dg-sidebar-width';

// Injected into <head>, so it outlives the component unless removed on destroy.
const SIDEBAR_STYLE_ELEMENT_ID = 'custom-styles';

// Mirrors the flyout's own max height in SCSS; used to keep the card inside the viewport.
const FLYOUT_MAX_HEIGHT = 452;
const FLYOUT_VIEWPORT_MARGIN = 12;
const FLYOUT_ARROW_MIN_OFFSET = 18;

@Component({
    selector: 'cmdb-sidebar',
    templateUrl: './sidebar.component.html',
    styleUrls: ['./sidebar.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class SidebarComponent implements OnInit, AfterViewInit, OnDestroy {

    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    user: User;

    //Category data
    public categoryTree: CmdbCategoryTree;
    private categoryTreeSubscription: Subscription;

    //Types params
    public typesParams: CollectionParameters = {
        filter: undefined, limit: 0, sort: 'public_id', order: 1, page: 1
    };

    //Type data
    public typeList: CmdbType[] = [];
    public unCategorizedTypes: CmdbType[] = [];
    private unCategorizedTypesSubscription: Subscription;

    //Filter
    public filterTerm: UntypedFormControl = new UntypedFormControl('');
    private filterTermSubscription: Subscription;

    // String representation of currently selected tab menu in sidebar (Default is Categories)
    selectedMenu: string;

    // Sidebar expansion state
    isExpanded: boolean = false;
    isSidebarCollapsed: boolean = false;

    flyout: { group: string; top: number; arrowTop: number } | null = null;
    flyoutHovered = false;

    // Whether IPAM is unlocked for the active edition; gates the "Networks" tab and the network tree.
    public ipamAvailable = false;

    public readonly canViewIpam = inject(PermissionService).canAccess([IPAM_VIEW_RIGHT]);

    /* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor(
        private sidebarService: SidebarService,
        private typeService: TypeService,
        private renderer: Renderer2,
        private elementRef: ElementRef,
        private userService: UserService,
        private cdRed: ChangeDetectorRef,
        private premiumFeatureService: PremiumFeatureService
    ) {
        this.categoryTreeSubscription = new Subscription();
        this.unCategorizedTypesSubscription = new Subscription();
        this.filterTermSubscription = new Subscription();
        this.user = this.userService.getCurrentUser();
    }


    public ngOnInit(): void {
        this.renderer.addClass(document.body, 'sidebar-fixed');

        this.isSidebarCollapsed = this.readCollapsedState();

        if (this.user) {
            this.sidebarService.loadCategoryTree();
            this.categoryTreeSubscription = this.sidebarService.categoryTree.asObservable()
                .subscribe((categoryTree: CmdbCategoryTree) => {
                    this.categoryTree = categoryTree;

                    this.unCategorizedTypesSubscription = this.typeService.getUncategorizedTypes(false)
                        .subscribe((apiResponse: APIGetMultiResponse<CmdbType>) => {
                            this.unCategorizedTypes = apiResponse.results as Array<CmdbType>;
                            this.cdRed.detectChanges();
                        });

                    this.typeService.getTypes(this.typesParams).pipe(takeUntil(this.subscriber))
                        .subscribe((apiResponse: APIGetMultiResponse<CmdbType>) => {
                            this.typeList = apiResponse.results as Array<CmdbType>;
                        });
                });
        }

        this.selectedMenu = this.sidebarService.selectedMenu;

        // The stored tab outlives a logout, so it may be the previous user's.
        if (this.selectedMenu === 'ipam' && !this.canViewIpam) {
            this.setMenu('categories');
        }

        this.premiumFeatureService.isAvailable$(LicenseFeature.Ipam)
            .pipe(takeUntil(this.subscriber))
            .subscribe((available) => {
                this.ipamAvailable = available;
                this.cdRed.markForCheck();
            });
    }


    public ngAfterViewInit(): void {
        // The class binding restores the collapsed rail visually, but the sidebar width and
        // the #main margin are applied imperatively — reconcile them for the restored state.
        if (this.isSidebarCollapsed) {
            this.applySidebarWidth();
        }
    }


    public ngOnDestroy(): void {
        this.clearFlyoutCloseTimeout();
    
        this.subscriber?.next();
        this.subscriber?.complete();
    
        this.categoryTreeSubscription?.unsubscribe();
        this.unCategorizedTypesSubscription?.unsubscribe();
        this.filterTermSubscription?.unsubscribe();

        // Logout removes the sidebar; the next user must not see these responses.
        this.sidebarService.clearCache();

        this.renderer?.removeClass(document?.body, 'sidebar-fixed');
        this.renderer?.removeStyle(document?.documentElement, SIDEBAR_WIDTH_CSS_VARIABLE, RendererStyleFlags2.DashCase);
        document?.getElementById(SIDEBAR_STYLE_ELEMENT_ID)?.remove();
    }

    /* ------------------------------------------------ SIDEBAR HANDLING ------------------------------------------------ */

    /**
     * Whether the "Navigation View" top tab is active (either of its nested sub-tabs is selected).
     */
    get isNavigationView(): boolean {
        return this.selectedMenu === 'locations' || this.selectedMenu === 'ipam';
    }


    /**
     * Selects a top-level tab. Entering "Navigation View" defaults to the Locations sub-tab,
     * but preserves the last-used sub-tab when already inside the navigation view.
     *
     * @param tab the top-level tab to activate
     */
    selectTopTab(tab: 'categories' | 'navigation'): void {
        if (tab === 'categories') {
            this.setMenu('categories');
            return;
        }

        if (!this.isNavigationView) {
            this.setMenu('locations');
        }
    }


    /**
     * Selects a nested tab inside the "Navigation View".
     *
     * @param tab the nested tab to activate
     */
    selectNavTab(tab: 'locations' | 'ipam'): void {
        this.setMenu(tab);
    }


    /** Opens the IPAM upgrade showcase from the locked network area. */
    promptIpamUpgrade(): void {
        this.premiumFeatureService.promptUpgrade(LicenseFeature.Ipam);
    }


    private setMenu(menu: string): void {
        this.selectedMenu = menu;
        this.sidebarService.selectedMenu = menu;
    }


    /**
     * Toggle the expansion state of the sidebar and dynamically update its width and related styles.
     * This function is called when the user clicks on the expand/collapse button.
     */
    public onExpandClicked() {
        // Toggle the expansion state
        this.isExpanded = !this.isExpanded;
        
        // Trigger change detection to update the view
        this.cdRed.markForCheck();
        
        // Dynamically set the width of the sidebar
        const newWidth = this.isExpanded ? '500px' : '230px';
        this.setSidebarWidth(newWidth);
        this.updateDynamicStyles(newWidth);
    }



    private setSidebarWidth(newWidth: string) {
        const sidebar = this.elementRef.nativeElement.querySelector('#sidebar');
        this.renderer.setStyle(sidebar, 'width', newWidth);
    }


    private updateDynamicStyles(newWidth: string) {
        this.renderer.setStyle(document.documentElement, SIDEBAR_WIDTH_CSS_VARIABLE, newWidth, RendererStyleFlags2.DashCase);

        const styles = `
        .sidebar-fixed #main {
            margin-left: ${newWidth};
            margin-top: $navbar-height;
        }
    
        @media (max-width: 767.98px) {
            .sidebar-fixed #main {
            margin-left: 0;
            }
        }
        `;

        let styleElement = document.getElementById(SIDEBAR_STYLE_ELEMENT_ID) as HTMLStyleElement;

        if (!styleElement) {
            styleElement = document.createElement('style');
            styleElement.id = SIDEBAR_STYLE_ELEMENT_ID;
            document.head.appendChild(styleElement);
        }

        styleElement.textContent = styles;
        const main = this.elementRef.nativeElement.querySelector('.sidebar-fixed #main');

        if (main) {
            this.renderer.setStyle(main, 'margin-left', newWidth);
        }
    }


    toggleSidebar(): void {
        this.isSidebarCollapsed = !this.isSidebarCollapsed;
        this.cdRed.markForCheck();
        this.applySidebarWidth();
        this.persistCollapsedState(this.isSidebarCollapsed);
    }


    private applySidebarWidth(): void {
        const w = this.isSidebarCollapsed ? '72px' : '230px';
        this.setSidebarWidth(w);
        this.updateDynamicStyles(w);
    }


    private readCollapsedState(): boolean {
        try {
            return localStorage.getItem(SIDEBAR_COLLAPSED_STORAGE_KEY) === 'true';
        } catch {
            return false;
        }
    }


    private persistCollapsedState(collapsed: boolean): void {
        try {
            localStorage.setItem(SIDEBAR_COLLAPSED_STORAGE_KEY, String(collapsed));
        } catch {
            // Storage may be unavailable (private mode / quota); a UI preference is non-critical.
        }
    }

    private flyoutCloseTimeout: ReturnType<typeof setTimeout> | null = null;

    /** Keeps a flyout opened low on the rail inside the viewport. */
    private clampFlyoutTop(top: number): number {
        const highest = FLYOUT_VIEWPORT_MARGIN;
        const lowest = window.innerHeight - FLYOUT_MAX_HEIGHT - FLYOUT_VIEWPORT_MARGIN;

        return Math.max(highest, Math.min(top, Math.max(highest, lowest)));
    }

    private clearFlyoutCloseTimeout(): void {
        if (this.flyoutCloseTimeout) {
            clearTimeout(this.flyoutCloseTimeout);
            this.flyoutCloseTimeout = null;
        }
    }
    
    onGroupMouseEnter(group: string, event: MouseEvent): void {
        if (!this.isSidebarCollapsed) {
            return;
        }

        this.clearFlyoutCloseTimeout();
        this.flyoutHovered = false;
    
        const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
        const top = this.clampFlyoutTop(rect.top);

        this.flyout = {
            group,
            top,
            // The arrow tracks the icon even when the card had to be pushed up to fit.
            arrowTop: Math.max(FLYOUT_ARROW_MIN_OFFSET, Math.round(rect.top + rect.height / 2 - top))
        };

        this.cdRed.markForCheck();
    }
    
    onGroupMouseLeave(): void {
        this.clearFlyoutCloseTimeout();
    
        this.flyoutCloseTimeout = setTimeout(() => {
            if (!this.flyoutHovered) {
                this.flyout = null;
                this.cdRed.markForCheck();
            }
    
            this.flyoutCloseTimeout = null;
        }, 120);
    }
    
    onFlyoutMouseEnter(): void {
        this.clearFlyoutCloseTimeout();
        this.flyoutHovered = true;
    }
    
    onFlyoutMouseLeave(): void {
        this.flyoutHovered = false;
    
        this.clearFlyoutCloseTimeout();
    
        this.flyoutCloseTimeout = setTimeout(() => {
            this.flyout = null;
            this.cdRed.markForCheck();
            this.flyoutCloseTimeout = null;
        }, 80);
    }
}
