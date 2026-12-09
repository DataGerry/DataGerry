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

import { Component, OnInit, Renderer2, ChangeDetectorRef, ChangeDetectionStrategy } from '@angular/core';
import { Location } from '@angular/common';
import { LogService } from '../../services/log.service';
import { ActivatedRoute } from '@angular/router';
import { CmdbLog } from '../../models/cmdb-log';
import { RenderResult } from '../../models/cmdb-render';
import { CmdbMode } from '../../modes.enum';
import { UntypedFormGroup } from '@angular/forms';

@Component({
    selector: 'cmdb-object-log',
    templateUrl: './object-log.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ObjectLogComponent implements OnInit {

    private logID: number;
    public log: CmdbLog;
    public completeLogList: CmdbLog[];
    public mode: CmdbMode.View;
    public renderForm: UntypedFormGroup;
    public compareForm: UntypedFormGroup;
    public renderResult: RenderResult | null = null;
    public compareResult: RenderResult | null = null;
    public renderUnavailable = false;
    public compareUnavailable = false;

    constructor(private logService: LogService, private activateRoute: ActivatedRoute, private render: Renderer2,
        private readonly changeDetectorRef: ChangeDetectorRef, private location: Location) {
        this.renderForm = new UntypedFormGroup({});
        this.compareForm = new UntypedFormGroup({});
        this.activateRoute.params.subscribe((params) => {
            this.logID = params.publicID;
        });
    }


    public ngOnInit(): void {
        this.logService.getLog(this.logID).subscribe((log: CmdbLog) => {
            this.log = log;
            this.renderResult = parseRenderState(log.render_state);
            this.renderUnavailable = !this.renderResult;
        },
            (error) => {
                // console.error(error);
            },
            () => {
                this.logService.getCorrespondingLogs(this.logID).subscribe((logs: CmdbLog[]) => {
                    this.completeLogList = logs;
                });
            });
    }


    ngAfterViewChecked(): void {
        this.changeDetectorRef.detectChanges();
    }


    public loadCompareRender(logID: number) {
        const selectedCompareLog = this.completeLogList?.find(compareLog => compareLog.public_id == logID);

        if (!selectedCompareLog) {
            return;
        }

        this.compareForm = new UntypedFormGroup({});
        this.compareResult = parseRenderState(selectedCompareLog.render_state);
        this.compareUnavailable = !this.compareResult;
        this.markDifferences();
    }


    private markDifferences() {
        // Without both versions nothing is compared, so earlier marks are only cleared.
        const changedInField = this.renderResult && this.compareResult
            ? this.renderResult.fields.filter(this.comparer(this.compareResult.fields))
            : [];

        Object.keys(this.renderForm.controls).forEach(key => {
            // Only input-based fields can be marked; a link or person field shows no input.
            const input = document.querySelector(`input[name='${key}']`);

            if (!input) {
                return;
            }

            input.classList.remove('bg-success', 'text-white');
            if (changedInField.some((item) => item.name === key)) {
                input.classList.add('bg-success', 'text-white');
            }
        });
    }


    private comparer(otherArray) {
        return (current) => {
            return otherArray.filter((other) => {
                return other.value === current.value && other.name === current.name;
            }).length === 0;
        };
    }

    /**
     * Navigates back to the previous page in the browser's history.
     */
    goBack(): void {
        this.location.back();
    }

}


/** The object picture of a log entry, or null when it is missing or unreadable. */
function parseRenderState(renderState: string | null | undefined): RenderResult | null {
    if (!renderState) {
        return null;
    }

    try {
        return JSON.parse(renderState);
    } catch {
        return null;
    }
}
