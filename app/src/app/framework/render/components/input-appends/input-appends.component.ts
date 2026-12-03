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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/

import { Component, ChangeDetectionStrategy } from '@angular/core';
import { RenderFieldComponent } from '../../fields/components.fields';
import { toUtcDateString } from 'src/app/core/utils/date.utils';

@Component({
    selector: 'cmdb-input-appends',
    templateUrl: './input-appends.component.html',
    styleUrls: ['./input-appends.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class InputAppendsComponent extends RenderFieldComponent {

  constructor() {
    super();
  }

  public changeValueToDefault() {
    if (this.data.default && this.data.type === 'date') {
      // The date input reads YYYY-MM-DD; a stored default is a UTC calendar day.
      this.controller.setValue(toUtcDateString(this.data.default));
    } else {
      this.controller.setValue(this.data.default ? this.data.default : null);
    }
    this.controller.markAsDirty({onlySelf: true});
    this.controller.markAsTouched({onlySelf: true});
    this.parentFormGroup.markAsTouched({onlySelf: true});
    this.parentFormGroup.markAsDirty({onlySelf: true});
  }
}
