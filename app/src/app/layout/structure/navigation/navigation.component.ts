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
import { Component, OnInit, inject, ChangeDetectionStrategy } from '@angular/core';

import * as jQuery from 'jquery';

import { AuthService } from '../../../modules/auth/services/auth.service';
import { UserService } from '../../../management/services/user.service';
import { GroupService } from '../../../management/services/group.service';

import { User } from '../../../management/models/user';
import { Group } from '../../../management/models/group';
import { ObjectService } from 'src/app/framework/services/object.service';
import { catchError, finalize, forkJoin, map, Observable, of, Subscription, switchMap } from 'rxjs';
import { environment } from '../../../../environments/environment';

import { Router } from '@angular/router';
import { NotificationQuery } from 'src/app/core/state/notification/notification.query';
import { LICENSE_TIER_LABELS, LicenseFeature, LicenseTier } from 'src/app/settings/license-management/models/license.model';
import { PremiumFeatureService } from 'src/app/settings/license-management/premium-feature/premium-feature.service';
import { OnboardingTourService } from '../../onboarding-tour/services/onboarding-tour.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { AccessDataRulesTabsService } from 'src/app/settings/access-data-rules/services/access-data-rules-tabs.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ISMS_AREA_RIGHTS } from 'src/app/toolbox/isms/utils/isms-rights.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

declare global {
    interface Window { ATL_JQ_PAGE_PROPS: any; }
}

window.ATL_JQ_PAGE_PROPS = window.ATL_JQ_PAGE_PROPS || {};

@Component({
    selector: 'cmdb-navigation',
    templateUrl: './navigation.component.html',
    styleUrls: ['./navigation.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class NavigationComponent implements OnInit {

    public user: User;
    public groupLabels: string[] = [];

    public usedObjects: number = 0;
    public totalObjects: number = 0;
    public isCloudMode = environment.cloudMode;
    public featurePreviewMode = environment.featurePreviewMode;
    public isNotificationDrawerOpen = false;
    public readonly notificationCount$: Observable<number>;
    public readonly edition$: Observable<{ label: string; cssClass: string } | null>;
    public readonly LicenseFeature = LicenseFeature;
    configItemsLimit: number;
    private subscription: Subscription;
    private premiumSubscription?: Subscription;
    private lockedFeatures = new Set<LicenseFeature>();
    private readonly onboardingTourService = inject(OnboardingTourService);
    private readonly loaderService = inject(LoaderService);
    private readonly accessDataRulesTabsService = inject(AccessDataRulesTabsService);
    private readonly permissionService = inject(PermissionService);
    private readonly frameworkMenuRights = [
        'base.framework.object.add',
        'base.framework.type.view',
        'base.framework.category.view',
        'base.framework.sectionTemplate.view',
        'base.framework.relation.view',
        'base.framework.objectGroup.view',
    ];
    private readonly settingsMenuRights = [
        'base.system.edit',
        'base.user-management.group.view',
        'base.user-management.user.*',
        'base.framework.log.view',
    ];
    /** Only the on-premise Settings entries need these. */
    private readonly onPremiseSettingsMenuRights = [
        'base.license.view',
        'base.system.view',
    ];


    public get canOpenAccessDataRules(): boolean {
        return this.accessDataRulesTabsService.canOpenArea();
    }


    /** Hides the Framework menu when none of its entries is reachable. */
    public get canOpenFrameworkMenu(): boolean {
        return this.frameworkMenuRights.some(right => this.permissionService.canAccess([right]));
    }


    /** Hides the Settings menu when none of its entries is reachable. */
    public get canOpenSettingsMenu(): boolean {
        const rights = this.isCloudMode
            ? this.settingsMenuRights
            : [...this.settingsMenuRights, ...this.onPremiseSettingsMenuRights];

        return this.canOpenAccessDataRules
            || this.canStartProductTour
            || rights.some(right => this.permissionService.canAccess([right]));
    }


    public get canStartProductTour(): boolean {
        return this.permissionService.canAccess(['base.framework.type.add', 'base.framework.category.add']);
    }


    public get canOpenIsms(): boolean {
        return this.permissionService.canAccessAny(ISMS_AREA_RIGHTS);
    }


    /* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor(
        public authService: AuthService,
        private userService: UserService,
        private groupService: GroupService,
        private objectService: ObjectService,
        private router: Router,
        private notificationQuery: NotificationQuery,
        private premiumFeatureService: PremiumFeatureService
    ) {
        this.user = this.userService.getCurrentUser();
        this.notificationCount$ = this.notificationQuery.selectCount();
        this.edition$ = this.isCloudMode
            ? of(null)
            : this.premiumFeatureService.currentEdition$().pipe(
                map((tier) => this.toEditionBadge(tier))
            );
    }


    public ngOnInit(): void {
        if (this.user) {

            this.objectService.countObjects().pipe(
                switchMap(() => this.objectService.getLastObjectCount())
            ).subscribe(count => {
                this.usedObjects = count;
            });

            this.loadUserGroups();

            this.subscription = this.objectService.getConfigItemsLimit().subscribe({
                next: (limit) => {
                    this.totalObjects = limit;
                }
            });

        }

        this.resolveLockedPremiumFeatures();
        this.dropdownSubmenu();
    }


    ngOnDestroy(): void {
        if (this.subscription) {
            this.subscription.unsubscribe();
        }

        this.premiumSubscription?.unsubscribe();
    }

    /* ------------------------------------------------ HELPER FUNCTIONS ------------------------------------------------ */

    /**
     * Logout the user via the menu in top right corner
     */
    public logout(): void {
        this.authService.logout();
    }


    /**
     * Whether a premium toolbox feature is locked for the active edition. Drives the "Pro" badge;
     * always false for Cloud and licensed Self-Hosted installs, so no badge is shown there.
     */
    public isLocked(feature: LicenseFeature): boolean {
        return this.lockedFeatures.has(feature);
    }


    /**
     * Tracks which premium toolbox features are locked for the active edition so the matching cards
     * can surface a "Pro" badge. The watcher re-emits on license import/removal, keeping the badges
     * in sync without a reload. Cloud installs short-circuit to "all unlocked" inside the service.
     */
    private resolveLockedPremiumFeatures(): void {
        this.premiumSubscription = this.premiumFeatureService
            .watchLockedFeatures([
                LicenseFeature.DocumentGenerator,
                LicenseFeature.Automations,
                LicenseFeature.Isms
            ])
            .subscribe((locked) => {
                this.lockedFeatures = locked;
            });
    }


    /**
     * Maps the effective license tier to the navbar edition pill: a human-readable label plus a
     * tier-scoped style class. An unknown but licensed tier falls back to a neutral "Licensed" badge.
     */
    private toEditionBadge(tier: string): { label: string; cssClass: string } {
        const isKnown = (Object.values(LicenseTier) as string[]).includes(tier);
        const label = LICENSE_TIER_LABELS[tier as LicenseTier] ?? 'Licensed';
        const key = isKnown ? tier : 'default';

        return { label, cssClass: `edition-badge edition-badge--${key}` };
    }


    /** Refreshes the stored rights and shows the labels of all the user's groups. */
    private loadUserGroups(): void {
        this.loaderService.show();

        this.authService.refreshUserRights().pipe(
            // Reading a group needs group.view, so a group the user may not read is skipped.
            switchMap(({ group_ids }) => forkJoin(group_ids.map(groupID =>
                this.groupService.getGroup(groupID).pipe(catchError(() => of(null)))
            ))),
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: (groups: Array<Group | null>) => {
                this.groupLabels = groups.filter(Boolean).map(group => group.label ?? group.name);
            },
            // The rights stored at login stay in place.
            error: () => { }
        });
    }


    private dropdownSubmenu() {
        $('.dropdown-menu a.dropdown-toggle').on('click', (e) => {
            if (!$(this).next().hasClass('show')) {
                $(this).parents('.dropdown-menu').first().find('.show').removeClass('show');
            }

            const $subMenu = $(this).next('.dropdown-menu');
            $subMenu.toggleClass('show');

            $(this).parents('li.nav-item.dropdown.show').on('hidden.bs.dropdown', () => {
                $('.dropdown-submenu .show').removeClass('show');
            });

            return false;
        });
    }


    public visibilitySidebar() {
        document.getElementById('sidebar')?.classList.toggle('set-sidebar-visible');
    }


    public feedback() {
        jQuery.ajax({
            url: "https://becon88.atlassian.net/s/d41d8cd98f00b204e9800998ecf8427e-T/6i46lu/b/8/b0105d975e9e59f24a3230a22972a71a/_/download/batch/com.atlassian.jira.collector.plugin.jira-issue-collector-plugin:issuecollector-embededjs/com.atlassian.jira.collector.plugin.jira-issue-collector-plugin:issuecollector-embededjs.js?locale=de-DE&collectorId=f2da5b6f",
            type: 'get',
            cache: true,
            dataType: 'script'
        });

        window.ATL_JQ_PAGE_PROPS = {
            "triggerFunction": function (showCollectorDialog) {
                showCollectorDialog();
            }
        };
    }


    /**
     * Open the DATAGERRY Assistant from the Toolbox
     */
    public openIntroModal() {
        this.authService.showIntro(true);
    }


    public startTour(): void {
        this.onboardingTourService.start();
    }


    /**
     * Calculates the percentage of used objects relative to the total objects.
     * @returns A number representing the usage percentage.
     */
    get percentage(): number {
        return (this.usedObjects / this.totalObjects) * 100;
    }


    /**
     * Determines the color of the progress bar based on the usage percentage.
     * @returns A string representing the color of the progress bar.
     */
    getProgressBarColor(): string {
        if (this.percentage <= 50) {
            return 'green';
        } else if (this.percentage <= 85) {
            return 'rgb(255, 193, 7)';
        } else {
            return 'red';
        }
    }


    /**
     * Determines the text color for the percentage display based on the usage percentage.
     * @returns A string representing the text color in HEX format.
     */
    getTextColor(): string {
        return this.percentage > 85 ? '#fff' : '#000'; // Use white text on high usage (red background)
    }


    public goToAiPromptPage(): void {
        this.router.navigate(['/ai-assistant']);
    }


    public toggleNotificationDrawer(): void {
        this.isNotificationDrawerOpen = !this.isNotificationDrawerOpen;
    }

    
    public closeNotificationDrawer(): void {
        this.isNotificationDrawerOpen = false;
    }


    public formatNotificationCount(count: number | null): string {
        if (!count || count <= 0) {
            return '';
        }

        return count > 9 ? '9+' : `${count}`;
    }
}
