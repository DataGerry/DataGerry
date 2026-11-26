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
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Explains why a delete is refused and lists what holds the item; offers no delete. */
@Component({
    selector: 'app-delete-blocked-modal',
    imports: [CoreModule],
    templateUrl: './delete-blocked-modal.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class DeleteBlockedModalComponent {
    public eyebrow = '';
    public title = '';
    public message = '';
    public items: string[] = [];

    public readonly activeModal = inject(NgbActiveModal);
}
