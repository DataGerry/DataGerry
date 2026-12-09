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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Injectable, inject } from '@angular/core';

import { Observable, forkJoin } from 'rxjs';
import { map } from 'rxjs/operators';

import { fallbackOnForbidden } from 'src/app/core/utils/forbidden-fallback.util';
import { SortDirection } from 'src/app/layout/table/table.types';
import { CollectionParameters } from 'src/app/services/models/api-parameter';

import { ExtendableOptionService } from '../../services/extendable-option.service';
import { RiskClassService } from '../../services/risk-class.service';
import { RiskMatrixService } from '../../services/risk-matrix.service';
import { RiskClass } from '../../models/risk-class.model';
import { RiskMatrixCell } from '../../models/risk-matrix.model';
import { RiskAssessmentListLookups } from '../../models/risk-assessment-list.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({
    providedIn: 'root'
})
export class RiskAssessmentListLookupService {

    private readonly optionService = inject(ExtendableOptionService);
    private readonly riskMatrixService = inject(RiskMatrixService);
    private readonly riskClassService = inject(RiskClassService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Labels and colours for the list; each one the user may not read comes back empty. */
    public loadLookups(): Observable<RiskAssessmentListLookups> {
        const allItems: CollectionParameters = {
            filter: '', limit: 0, page: 1,
            sort: 'public_id', order: SortDirection.ASCENDING
        };

        return forkJoin({
            states: this.optionService.getOptionLabelsByType('IMPLEMENTATION_STATE'),
            matrix: this.riskMatrixService.getRiskMatrix(1).pipe(
                map(response => this.toMatrixCells(response)),
                fallbackOnForbidden<RiskMatrixCell[]>([])
            ),
            classes: this.riskClassService.getRiskClasses(allItems).pipe(
                map(response => response.results),
                fallbackOnForbidden<RiskClass[]>([])
            )
        }).pipe(
            map(({ states, matrix, classes }) => ({
                implementationStates: new Map(states.map(state => [state.public_id, state.value])),
                riskMatrix: matrix,
                riskClasses: new Map(classes.map(riskClass => [riskClass.public_id, riskClass]))
            }))
        );
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** The matrix arrives either wrapped in `result` or bare, with numbers sometimes as strings. */
    private toMatrixCells(response: unknown): RiskMatrixCell[] {
        const body = response as { result?: { risk_matrix?: RiskMatrixCell[] }; risk_matrix?: RiskMatrixCell[] };
        const cells = body?.result?.risk_matrix ?? body?.risk_matrix ?? [];

        return cells.map(cell => ({
            ...cell,
            impact_value: Number(cell.impact_value),
            likelihood_value: Number(cell.likelihood_value)
        }));
    }
}
