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

import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
import { environment } from 'src/environments/environment';
import { ADMIN_GROUP_ID, USER_GROUP_ID } from 'src/app/core/models/user-group.model';
import { Group } from '../../../models/group';

@Component({
    selector: 'cmdb-group-table-actions',
    templateUrl: './group-table-actions.component.html',
    styleUrls: ['./group-table-actions.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class GroupTableActionsComponent {

  /** The User group is deletable on premise only. */
  public readonly notDeleteAbleGroups: Array<number> = environment.cloudMode
    ? [ADMIN_GROUP_ID, USER_GROUP_ID]
    : [ADMIN_GROUP_ID];

  @Input() group: Group;

}
