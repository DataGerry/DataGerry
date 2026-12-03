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
import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject } from '@angular/core';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
import { AccessHistoryDiffRow, AccessHistoryEntry } from '../../models/access-history.model';
import {
    buildHistoryDiff,
    historyActionLabel,
    historyKindLabel,
    historySourceLabel
} from '../../utils/access-history.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** One change history entry with its before / after of each changed key. */
@Component({
    selector: 'app-access-history-entry-modal',
    imports: [CoreModule, DatePipe],
    templateUrl: './access-history-entry-modal.component.html',
    styleUrls: ['./access-history-entry-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AccessHistoryEntryModalComponent implements OnInit {
    public entry: AccessHistoryEntry;
    /** Labels of the user groups the entry concerns. */
    public groupLabels: ReadonlyMap<number, string> = new Map();
    /** The changed document as the list names it. */
    public documentText = '';

    public readonly activeModal = inject(NgbActiveModal);

    public diffRows: AccessHistoryDiffRow[] = [];
    public showBefore = true;
    public showAfter = true;
    public actionLabel = '';
    public kindLabel = '';
    public sourceLabel = '';
    public groupNames = '';

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.diffRows = buildHistoryDiff(this.entry);
        this.showBefore = this.entry.action !== 'create';
        this.showAfter = this.entry.action !== 'delete';
        this.actionLabel = historyActionLabel(this.entry.action);
        this.kindLabel = historyKindLabel(this.entry.kind);
        this.sourceLabel = historySourceLabel(this.entry.source);
        this.groupNames = (this.entry.group_ids ?? [])
            .map(groupId => this.groupLabels.get(groupId) ?? `Group ${groupId}`)
            .join(', ');
    }
}
