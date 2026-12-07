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

import { toSafeWebUrl } from '../../../utils/web-link.util';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A link field value: a new-tab link when it is an http(s) address, plain text otherwise. */
@Component({
    selector: 'app-link-value',
    templateUrl: './link-value.component.html',
    styleUrls: ['./link-value.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class LinkValueComponent {

    public readonly value = input<unknown>(null);

    public readonly emptyText = input('');

    public readonly href = computed(() => toSafeWebUrl(this.value()));

    public readonly text = computed(() => {
        const value = this.value();

        return value === null || value === undefined ? '' : String(value);
    });
}
