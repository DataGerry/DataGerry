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
import { NgModule } from '@angular/core';
import { Routes, RouterModule } from '@angular/router';

import { AuthGuard } from '../auth/guards/auth.guard';
import { PermissionGuard } from '../auth/guards/permission.guard';
import { anyRightGuard } from '../auth/guards/rights.guard';
import { ISMS_AREA_RIGHTS } from '../../toolbox/isms/utils/isms-rights.utils';
import { premiumFeatureGuard } from '../../settings/license-management/premium-feature/premium-feature.guard';
import { LicenseFeature } from '../../settings/license-management/models/license.model';

import { DashboardComponent } from '../../components/dashboard/dashboard.component';
import { AutomationsWrapperComponent } from '../../toolbox/automations/components/automations-wrapper/automations-wrapper.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const routes: Routes = [
    {
        path: '',
        data: {
            breadcrumb: 'Dashboard'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        component: DashboardComponent
    },
    {
        path: 'error',
        data: {
            breadcrumb: 'Error'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../error/error.module').then(m => m.ErrorModule)
    },
    {
        path: 'search',
        data: {
            breadcrumb: 'Search'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../search/search.module').then(m => m.SearchModule)
    },
    {
        path: 'framework',
        data: {
            breadcrumb: 'Framework'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../../framework/framework.module').then(m => m.FrameworkModule)
    },
    {
        path: 'import',
        data: {
            breadcrumb: 'Import'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../import/import.module').then(m => m.ImportModule)
    },
    {
        path: 'export',
        data: {
            breadcrumb: 'Export'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../../export/export.module').then(m => m.ExportModule)
    },
    {
        path: 'isms',
        data: {
            breadcrumb: 'ISMS',
            premiumFeature: LicenseFeature.Isms
        },
        canActivate: [AuthGuard, anyRightGuard(ISMS_AREA_RIGHTS), premiumFeatureGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../../toolbox/isms/isms.module').then(m => m.ISMSModule)
    },
    {
        path: 'automations',
        component: AutomationsWrapperComponent,
        data: {
            breadcrumb: 'Automations',
            premiumFeature: LicenseFeature.Automations
        },
        canActivate: [AuthGuard, premiumFeatureGuard],
        canActivateChild: [AuthGuard, PermissionGuard],
        children: [
            {
                path: '',
                data: {
                    right: 'base.openCelium.connection.view'
                },
                loadChildren: () => import('../../toolbox/automations/automations.module').then(m => m.AutomationsModule)
            },
            {
                path: 'connectors',
                data: {
                    breadcrumb: 'Connectors',
                    right: 'base.openCelium.connector.view'
                },
                canActivate: [AuthGuard, PermissionGuard],
                canActivateChild: [AuthGuard, PermissionGuard],
                loadChildren: () => import('../../toolbox/automations/connectors/connectors.module').then(m => m.ConnectorsModule)
            },
            {
                path: 'licenses',
                data: {
                    breadcrumb: 'Licenses',
                    right: 'base.openCelium.connection.view'
                },
                canActivate: [AuthGuard, PermissionGuard],
                canActivateChild: [AuthGuard, PermissionGuard],
                loadChildren: () => import('../../toolbox/automations/licenses/licenses.module').then(m => m.LicensesModule)
            }
        ]
    },
    {
        path: 'ci-explorer',
        canActivate: [AuthGuard, PermissionGuard],
        canActivateChild: [AuthGuard, PermissionGuard],
        data: {
            breadcrumb: 'CI Explorer',
            right: 'base.framework.ciExplorer.view'
        },
        loadChildren: () => import('../../toolbox/ci-explorer-launcher/ci-explorer-launch.module').then(m => m.CiExplorerLaunchModule)
    },
    {
        path: 'management',
        data: {
            breadcrumb: 'User-Management'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../../management/management.module').then(m => m.ManagementModule),
    },
    {
        path: 'docapi',
        data: {
            breadcrumb: 'Document Generator',
            right: 'base.docapi.template.view',
            premiumFeature: LicenseFeature.DocumentGenerator
        },
        canActivate: [AuthGuard, premiumFeatureGuard, PermissionGuard],
        canActivateChild: [AuthGuard, PermissionGuard],
        loadChildren: () => import('../docapi/docapi.module').then(m => m.DocapiModule)
    },
    {
        path: 'settings',
        data: {
            breadcrumb: 'Settings'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../../settings/settings.module').then(m => m.SettingsModule)
    },
    {
        path: 'info',
        data: {
            breadcrumb: 'Info'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../info/info.module').then(m => m.InfoModule)
    },
    {
        path: 'filemanager',
        data: {
            breadcrumb: 'Filemanager'
        },
        canActivate: [AuthGuard],
        canActivateChild: [AuthGuard],
        loadChildren: () => import('../../filemanager/filemanager.module').then(m => m.FilemanagerModule)
    },
    {
        path: 'reports',
        data: {
            breadcrumb: 'Reports',
            right: 'base.framework.report.view'
        },
        canActivate: [AuthGuard, PermissionGuard],
        canActivateChild: [AuthGuard, PermissionGuard],
        loadChildren: () => import('../../toolbox/reporting/reporting.module').then(m => m.ReportingModule)
    },
    {
        path: 'webhooks',
        canActivate: [AuthGuard, PermissionGuard],
        canActivateChild: [AuthGuard, PermissionGuard],
        data: {
            right: 'base.framework.webhook.view'
        },
        loadChildren: () =>
            import('../../toolbox/webhook/webhook.module').then((m) => m.WebhookModule)
    }
];

@NgModule({
    imports: [RouterModule.forChild(routes)],
    exports: [RouterModule]
})
export class MainRoutingModule { }
