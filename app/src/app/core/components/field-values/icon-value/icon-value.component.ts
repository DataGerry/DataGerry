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
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { toSafeIconSrc } from '../../../utils/icon-value.util';
/* ------------------------------------------------------------------------------------------------------------------ */

/** An icon field value; anything but a raster image data URI shows as empty. */
@Component({
    selector: 'app-icon-value',
    templateUrl: './icon-value.component.html',
    styleUrls: ['./icon-value.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class IconValueComponent {

    public readonly value = input<unknown>(null);

    /** Alternative text of the image, usually the field label. */
    public readonly label = input('');

    /** Edge of the square box in pixels; the image keeps its aspect ratio inside it. */
    public readonly size = input(32);

    public readonly emptyText = input('');

    public readonly src = computed(() => toSafeIconSrc(this.value()));
}
