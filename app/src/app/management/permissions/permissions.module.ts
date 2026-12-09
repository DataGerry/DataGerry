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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/

import { NgModule } from '@angular/core';
import { CommonModule } from '@angular/common';

import { PermissionsRoutingModule } from './permissions-routing.module';
import { PermissionsComponent } from './permissions.component';
import { TableModule } from '../../layout/table/table.module';
import { PermissionTableGroupsCellComponent } from './components/permission-table-groups-cell/permission-table-groups-cell.component';
import { PermissionGroupsModalComponent } from './modals/permission-groups-modal/permission-groups-modal.component';
import { GroupsModule } from '../groups/groups.module';
import { LayoutModule } from 'src/app/layout/layout.module';
import { CoreModule } from 'src/app/core/core.module';

@NgModule({
  imports: [
    CommonModule,
    PermissionsRoutingModule,
    TableModule,
    GroupsModule,
    CoreModule
  ],
  declarations: [
    PermissionsComponent,
    PermissionTableGroupsCellComponent,
    PermissionGroupsModalComponent
  ]
})
export class PermissionsModule {
}
