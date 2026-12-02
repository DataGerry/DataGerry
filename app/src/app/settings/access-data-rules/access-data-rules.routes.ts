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
import { inject } from '@angular/core';
import { Routes } from '@angular/router';

import { PermissionGuard } from 'src/app/modules/auth/guards/permission.guard';
import { PERSON_SYNC_EDIT_RIGHT } from 'src/app/management/models/person-sync';
import { ACCESS_VIEW_RIGHT } from './models/access-rights.model';
import { AccessDataRulesTabsService } from './services/access-data-rules-tabs.service';
/* ------------------------------------------------------------------------------------------------------------------ */

export const ACCESS_DATA_RULES_ROUTES: Routes = [
    {
        path: '',
        canActivateChild: [PermissionGuard],
        loadComponent: () => import('./access-data-rules-shell.component').then(m => m.AccessDataRulesShellComponent),
        children: [
            {
                path: '',
                pathMatch: 'full',
                redirectTo: () => inject(AccessDataRulesTabsService).firstTabUrl()
            },
            {
                path: 'person-sync',
                data: { breadcrumb: 'Sync settings', right: PERSON_SYNC_EDIT_RIGHT },
                loadComponent: () => import('./access-data-rules.component').then(m => m.AccessDataRulesComponent)
            },
            {
                path: 'field-classes',
                data: { breadcrumb: 'Field Classes', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/field-classes/field-classes.component')
                    .then(m => m.FieldClassesComponent)
            },
            {
                path: 'field-protection',
                data: { breadcrumb: 'Field Protection', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/field-protection/field-protection.component')
                    .then(m => m.FieldProtectionComponent)
            },
            {
                path: 'scope-roles',
                data: { breadcrumb: 'Scope Roles', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/scope-roles/scope-roles.component')
                    .then(m => m.ScopeRolesComponent)
            },
            {
                path: 'assignments',
                data: { breadcrumb: 'Assignments', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/assignments/assignments.component')
                    .then(m => m.AssignmentsComponent)
            },
            {
                path: 'field-rules',
                data: { breadcrumb: 'Field Rules', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/field-rules/field-rules.component')
                    .then(m => m.FieldRulesComponent)
            },
            {
                path: 'explanation',
                data: { breadcrumb: 'Explanation', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/access-explanation/access-explanation.component')
                    .then(m => m.AccessExplanationComponent)
            },
            {
                path: 'history',
                data: { breadcrumb: 'Change History', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/access-history/access-history.component')
                    .then(m => m.AccessHistoryComponent)
            },
            {
                path: 'migration',
                data: { breadcrumb: 'Migration', right: ACCESS_VIEW_RIGHT },
                loadComponent: () => import('./components/migration-report/migration-report.component')
                    .then(m => m.MigrationReportComponent)
            }
        ]
    }
];
