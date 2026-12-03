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

import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
import { LogMode } from '../../../../modes.enum';
import { FieldChangeRow } from './object-log-change-view.types';
import { ObjectLogRuleChange } from '../../../../models/cmdb-log';
import { markRuleChanges, pairByFieldName } from './object-log-change-view.utils';
/* ------------------------------------------------------------------------------------------------------------------ */
export const isArray = Array.isArray || (<T>(x: any): x is T[] => x && typeof x.length === 'number');

@Component({
    selector: 'cmdb-object-log-change-view',
    templateUrl: './object-log-change-view.component.html',
    styleUrls: ['./object-log-change-view.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ObjectLogChangeViewComponent {

    public readonly MODES = LogMode;
    private sortedChanges: any = {};
    private sortedRuleChanges: ObjectLogRuleChange[] = [];

    public fieldChanges: FieldChangeRow[] = [];

    // Change state for Log Objects
    @Input() mode: LogMode;

    @Input()
    public set changes(value: any) {
        if (value && !Array.isArray(value)) {
            this.sortedChanges = value;
            this.updateFieldChanges();
        }
    }


    /** The values Field Rules wrote on this entry. */
    @Input()
    public set ruleChanges(value: ObjectLogRuleChange[] | null | undefined) {
        this.sortedRuleChanges = Array.isArray(value) ? value : [];
        this.updateFieldChanges();
    }


    public get changes(): any {
        return this.sortedChanges;
    }


    private updateFieldChanges(): void {
        const value = this.sortedChanges;
        const rows = isArray(value?.old) && isArray(value?.new) ? pairByFieldName(value.old, value.new) : [];

        this.fieldChanges = this.sortedRuleChanges.length ? markRuleChanges(rows, this.sortedRuleChanges) : rows;
    }
}
