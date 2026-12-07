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
import { ChangeDetectionStrategy, Component, computed, signal } from '@angular/core';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Header toggle for `dg-modal`; the enclosing dialog grows via `.dg-modal-maximize--on` in `_modal.scss`. */
@Component({
    selector: 'dg-modal-maximize',
    standalone: false,
    templateUrl: './dg-modal-maximize.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush,
    host: {
        class: 'dg-modal-maximize',
        '[class.dg-modal-maximize--on]': 'maximized()'
    }
})
export class DgModalMaximizeComponent {

    public readonly maximized = signal(false);
    public readonly label = computed(() => this.maximized() ? 'Restore' : 'Maximize');
    public readonly icon = computed(() => this.maximized() ? 'fas fa-compress' : 'fas fa-expand');

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onToggle(): void {
        this.maximized.update(maximized => !maximized);
    }
}
