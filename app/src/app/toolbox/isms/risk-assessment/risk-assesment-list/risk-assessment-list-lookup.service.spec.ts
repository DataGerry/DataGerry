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
import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';

import { of, throwError } from 'rxjs';

import { RiskAssessmentListLookupService } from './risk-assessment-list-lookup.service';
import { ExtendableOptionService } from '../../services/extendable-option.service';
import { RiskClassService } from '../../services/risk-class.service';
import { RiskMatrixService } from '../../services/risk-matrix.service';
import { RiskAssessmentListLookups } from '../../models/risk-assessment-list.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const FORBIDDEN = new HttpErrorResponse({ status: 403 });

describe('RiskAssessmentListLookupService', () => {
    let service: RiskAssessmentListLookupService;
    let optionService: jasmine.SpyObj<ExtendableOptionService>;
    let riskMatrixService: jasmine.SpyObj<RiskMatrixService>;
    let riskClassService: jasmine.SpyObj<RiskClassService>;

    const load = (): RiskAssessmentListLookups | undefined => {
        let result: RiskAssessmentListLookups | undefined;
        service.loadLookups().subscribe(lookups => result = lookups);

        return result;
    };

    beforeEach(() => {
        optionService = jasmine.createSpyObj<ExtendableOptionService>('ExtendableOptionService', ['getOptionLabelsByType']);
        riskMatrixService = jasmine.createSpyObj<RiskMatrixService>('RiskMatrixService', ['getRiskMatrix']);
        riskClassService = jasmine.createSpyObj<RiskClassService>('RiskClassService', ['getRiskClasses']);

        optionService.getOptionLabelsByType.and.returnValue(of([
            { public_id: 2, value: 'Open', option_type: 'IMPLEMENTATION_STATE', predefined: true }
        ]));
        riskMatrixService.getRiskMatrix.and.returnValue(of({
            risk_matrix: [{
                row: 0, column: 0, risk_class_id: 7, impact_id: 1, likelihood_id: 1, calculated_value: 6,
                impact_value: '3' as unknown as number, likelihood_value: '2' as unknown as number
            }]
        }));
        riskClassService.getRiskClasses.and.returnValue(of({
            results: [{ public_id: 7, name: 'High', description: '', color: '#e53935', sort: 1 }]
        } as never));

        TestBed.configureTestingModule({
            providers: [
                { provide: ExtendableOptionService, useValue: optionService },
                { provide: RiskMatrixService, useValue: riskMatrixService },
                { provide: RiskClassService, useValue: riskClassService }
            ]
        });
        service = TestBed.inject(RiskAssessmentListLookupService);
    });

    it('maps labels, matrix cells and risk classes', () => {
        const lookups = load();

        expect(lookups?.implementationStates.get(2)).toBe('Open');
        expect(lookups?.riskClasses.get(7)?.color).toBe('#e53935');
        expect(lookups?.riskMatrix[0].impact_value).toBe(3);
        expect(lookups?.riskMatrix[0].likelihood_value).toBe(2);
    });

    it('reads a matrix wrapped in result', () => {
        riskMatrixService.getRiskMatrix.and.returnValue(of({
            result: { risk_matrix: [{ impact_value: 1, likelihood_value: 4 }] }
        } as never));

        expect(load()?.riskMatrix[0].likelihood_value).toBe(4);
    });

    it('keeps the other lookups when one is forbidden', () => {
        riskMatrixService.getRiskMatrix.and.returnValue(throwError(() => FORBIDDEN));
        riskClassService.getRiskClasses.and.returnValue(throwError(() => FORBIDDEN));

        const lookups = load();

        expect(lookups?.riskMatrix).toEqual([]);
        expect(lookups?.riskClasses.size).toBe(0);
        expect(lookups?.implementationStates.get(2)).toBe('Open');
    });

    it('fails on errors other than 403', () => {
        let error: unknown;
        const serverError = new HttpErrorResponse({ status: 500 });
        riskClassService.getRiskClasses.and.returnValue(throwError(() => serverError));

        service.loadLookups().subscribe({ error: err => error = err });

        expect(error).toBe(serverError);
    });
});
