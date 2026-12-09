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
import { TemplateRef } from '@angular/core';

import {
    buildRiskAssessmentColumns,
    combineFilters,
    riskAssessmentAddNavigation,
    riskAssessmentListContext,
    riskAssessmentPageCommands,
    riskAssessmentScopeFilter,
    riskColour,
    riskScore,
    toSearchFilter
} from './risk-assessment-list.utils';
import { RiskAssessmentListLookups } from '../models/risk-assessment-list.model';
import { RiskMatrixCell } from '../models/risk-matrix.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const RED = '#e53935';
const NO_RISK = '#f5f5f5';

function matrixCell(impact: number, likelihood: number, riskClassId: number): RiskMatrixCell {
    return {
        row: 0, column: 0, risk_class_id: riskClassId,
        impact_id: impact, impact_value: impact,
        likelihood_id: likelihood, likelihood_value: likelihood,
        calculated_value: impact * likelihood
    };
}

function lookups(overrides: Partial<RiskAssessmentListLookups> = {}): RiskAssessmentListLookups {
    return {
        implementationStates: new Map(),
        riskMatrix: [matrixCell(3, 2, 7)],
        riskClasses: new Map([[7, { public_id: 7, name: 'High', description: '', color: RED, sort: 1 }]]),
        ...overrides
    };
}

describe('risk assessment list utils', () => {

    describe('riskAssessmentListContext', () => {
        it('prefers risk, then object, then group, then report', () => {
            expect(riskAssessmentListContext({ riskId: 1, objectId: 2 })).toBe('RISK');
            expect(riskAssessmentListContext({ objectId: 2, groupId: 3 })).toBe('OBJECT');
            expect(riskAssessmentListContext({ groupId: 3 })).toBe('GROUP');
            expect(riskAssessmentListContext({ assessmentIds: [4] })).toBe('REPORT');
            expect(riskAssessmentListContext({ assessmentIds: null })).toBe('NONE');
        });
    });

    describe('riskAssessmentScopeFilter', () => {
        it('limits to the risk', () => {
            expect(riskAssessmentScopeFilter({ riskId: 5 })).toEqual({ risk_id: 5 });
        });

        it('limits to the object or the group by reference type', () => {
            expect(riskAssessmentScopeFilter({ objectId: 5 }))
                .toEqual({ $and: [{ object_id_ref_type: 'OBJECT' }, { object_id: 5 }] });
            expect(riskAssessmentScopeFilter({ groupId: 2 }))
                .toEqual({ $and: [{ object_id_ref_type: 'OBJECT_GROUP' }, { object_id: 2 }] });
        });

        it('limits to the report selection', () => {
            expect(riskAssessmentScopeFilter({ assessmentIds: [1, 3] })).toEqual({ public_id: { $in: [1, 3] } });
        });

        it('is empty without a scope', () => {
            expect(riskAssessmentScopeFilter({})).toEqual({});
        });
    });

    describe('toSearchFilter', () => {
        it('parses a JSON string', () => {
            expect(toSearchFilter('{"public_id": 3}')).toEqual({ public_id: 3 });
        });

        it('wraps a list of conditions in $or', () => {
            expect(toSearchFilter([{ a: 1 }, { b: 2 }])).toEqual({ $or: [{ a: 1 }, { b: 2 }] });
        });

        it('keeps an object', () => {
            expect(toSearchFilter({ a: 1 })).toEqual({ a: 1 });
        });

        it('is empty for invalid JSON or nothing', () => {
            expect(toSearchFilter('{not json')).toEqual({});
            expect(toSearchFilter(undefined)).toEqual({});
        });
    });

    describe('combineFilters', () => {
        it('returns a single filter as is', () => {
            expect(combineFilters({ risk_id: 1 }, {})).toEqual({ risk_id: 1 });
        });

        it('flattens nested $and into one list', () => {
            const scope = { $and: [{ object_id_ref_type: 'OBJECT' }, { object_id: 5 }] };

            expect(combineFilters(scope, { $or: [{ a: 1 }] })).toEqual({
                $and: [{ object_id_ref_type: 'OBJECT' }, { object_id: 5 }, { $or: [{ a: 1 }] }]
            });
        });

        it('is empty when every filter is empty', () => {
            expect(combineFilters({}, {})).toEqual({});
        });
    });

    describe('riskScore', () => {
        it('multiplies impact and likelihood', () => {
            expect(riskScore({ impacts: [], maximum_impact_value: 3, likelihood_value: 2 })).toBe(6);
        });

        it('is 0 when a value is missing', () => {
            expect(riskScore({ impacts: [], maximum_impact_value: 3 })).toBe(0);
            expect(riskScore(undefined)).toBe(0);
        });
    });

    describe('riskColour', () => {
        it('uses the risk class of the matching matrix cell', () => {
            expect(riskColour(lookups(), { impacts: [], maximum_impact_value: 3, likelihood_value: 2 })).toBe(RED);
        });

        it('falls back to grey without a matching cell, values or matrix', () => {
            const calculation = { impacts: [], maximum_impact_value: 3, likelihood_value: 2 };

            expect(riskColour(lookups(), { impacts: [], maximum_impact_value: 1, likelihood_value: 1 })).toBe(NO_RISK);
            expect(riskColour(lookups(), { impacts: [] })).toBe(NO_RISK);
            expect(riskColour(lookups({ riskMatrix: [] }), calculation)).toBe(NO_RISK);
        });

        it('falls back to grey when the risk classes could not be loaded', () => {
            const calculation = { impacts: [], maximum_impact_value: 3, likelihood_value: 2 };

            expect(riskColour(lookups({ riskClasses: new Map() }), calculation)).toBe(NO_RISK);
        });
    });

    describe('riskAssessmentPageCommands', () => {
        it('stays inside the list context', () => {
            expect(riskAssessmentPageCommands('RISK', { riskId: 1 }, 'view', 9))
                .toEqual(['/isms/risks', 1, 'risk-assessments', 'view', 9]);
            expect(riskAssessmentPageCommands('OBJECT', { objectId: 5 }, 'edit', 9))
                .toEqual(['/isms/objects', 5, 'risk-assessments', 'edit', 9]);
            expect(riskAssessmentPageCommands('GROUP', { groupId: 2 }, 'view', 9))
                .toEqual(['/isms/object-groups', 2, 'risk-assessments', 'view', 9]);
        });

        it('uses the context-free page for reports', () => {
            expect(riskAssessmentPageCommands('REPORT', { assessmentIds: [9] }, 'view', 9))
                .toEqual(['/isms/risk-assessments', 'view', 9]);
        });
    });

    describe('riskAssessmentAddNavigation', () => {
        it('passes the parent name the add page shows', () => {
            expect(riskAssessmentAddNavigation({ objectId: 5 }, 'Risk', 'Group'))
                .toEqual({ commands: ['/isms/objects', 5, 'risk-assessments', 'add'] });
            expect(riskAssessmentAddNavigation({ riskId: 1 }, 'Risk', 'Group'))
                .toEqual({ commands: ['/isms/risks', 1, 'risk-assessments', 'add'], state: { riskName: 'Risk' } });
            expect(riskAssessmentAddNavigation({ groupId: 2 }, 'Risk', 'Group')).toEqual({
                commands: ['/isms/object-groups', 2, 'risk-assessments', 'add'],
                state: { objectGroupName: 'Group' }
            });
            expect(riskAssessmentAddNavigation({}, '', '')).toEqual({ commands: ['/isms/risk-assessments/add'] });
        });
    });

    describe('buildRiskAssessmentColumns', () => {
        it('keeps the actions column fixed and binds each template', () => {
            const template = {} as TemplateRef<unknown>;
            const columns = buildRiskAssessmentColumns({
                risk: template, before: template, after: template,
                implementation: template, responsible: template, actions: template
            });

            expect(columns.map(column => column.name))
                .toEqual(['risk', 'risk_before', 'risk_after', 'implementation_status', 'responsible', 'actions']);
            expect(columns.find(column => column.name === 'actions')?.fixed).toBeTrue();
            expect(columns.every(column => column.template === template)).toBeTrue();
        });
    });
});
