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
import { RenderFieldComponent } from '../components.fields';

@Component({
    templateUrl: './text.component.html',
    styleUrls: ['./text.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class TextComponent extends RenderFieldComponent {

  private static instances = 0;

  private readonly instance = ++TextComponent.instances;

  public constructor() {
    super();
  }

  /** Unique per instance, as a page can render two forms with the same field names. */
  public get inputId(): string {
    return `text-${ this.data?.name }-${ this.instance }`;
  }

}
