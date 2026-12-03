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
import { Component, ChangeDetectionStrategy } from '@angular/core';

import { CmdbMode } from '../../../../framework/modes.enum';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-docapi-template-add',
    templateUrl: './docapi-add.component.html',
    styleUrls: ['./docapi-add.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class DocapiAddComponent {
  public mode: CmdbMode = CmdbMode.Create;
  public templateLabel: string = '';


  public onLabelChanged(label: string): void {
    this.templateLabel = label?.trim() ?? '';
  }
  

  /** Saving for a preview creates the template, so the page continues as an edit. */
  public onTemplateCreated(): void {
    this.mode = CmdbMode.Edit;
  }


  public get title(): string {
    const action = this.mode === CmdbMode.Edit ? 'Edit' : 'Add';
    return this.templateLabel ? `${action} ${this.templateLabel} Template` : `${action} Template`;
  }
}
