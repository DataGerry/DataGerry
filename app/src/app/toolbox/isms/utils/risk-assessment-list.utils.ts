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
import { Column } from 'src/app/layout/table/table.types';

import { RiskCalculationData } from '../models/risk-assessment.model';
import {
    RiskAssessmentColumnTemplates,
    RiskAssessmentListContext,
    RiskAssessmentListLookups,
    RiskAssessmentListScope,
    RiskAssessmentNavigation,
    RiskAssessmentPageAction
} from '../models/risk-assessment-list.model';

const NO_RISK_COLOUR = '#f5f5f5';

export function riskAssessmentListContext(scope: RiskAssessmentListScope): RiskAssessmentListContext {
    if (scope.riskId) { return 'RISK'; }
    if (scope.objectId) { return 'OBJECT'; }
    if (scope.groupId) { return 'GROUP'; }
    if (scope.assessmentIds) { return 'REPORT'; }

    return 'NONE';
}


export function riskAssessmentScopeFilter(scope: RiskAssessmentListScope): Record<string, unknown> {
    if (scope.riskId) {
        return { risk_id: scope.riskId };
    }
    if (scope.objectId) {
        return { $and: [{ object_id_ref_type: 'OBJECT' }, { object_id: scope.objectId }] };
    }
    if (scope.groupId) {
        return { $and: [{ object_id_ref_type: 'OBJECT_GROUP' }, { object_id: scope.groupId }] };
    }
    if (scope.assessmentIds) {
        return { public_id: { $in: scope.assessmentIds } };
    }

    return {};
}


/** The filter builder may return a JSON string, a list of conditions or an object. */
export function toSearchFilter(raw: unknown): Record<string, unknown> {
    try {
        if (typeof raw === 'string') {
            return JSON.parse(raw);
        }
        if (Array.isArray(raw)) {
            return { $or: raw };
        }
        if (raw && typeof raw === 'object') {
            return raw as Record<string, unknown>;
        }
    } catch {
        return {};
    }

    return {};
}


/** Joins the non-empty filters with one flat `$and`. */
export function combineFilters(...filters: Record<string, unknown>[]): Record<string, unknown> {
    const parts: Record<string, unknown>[] = [];

    const collect = (filter: Record<string, unknown>): void => {
        if (!filter || !Object.keys(filter).length) {
            return;
        }
        if (Array.isArray(filter['$and'])) {
            (filter['$and'] as Record<string, unknown>[]).forEach(collect);
        } else {
            parts.push(filter);
        }
    };

    filters.forEach(collect);

    if (parts.length > 1) {
        return { $and: parts };
    }

    return parts[0] ?? {};
}


export function riskScore(calculation?: RiskCalculationData): number {
    return (calculation?.maximum_impact_value ?? 0) * (calculation?.likelihood_value ?? 0);
}


export function riskColour(lookups: RiskAssessmentListLookups, calculation?: RiskCalculationData): string {
    const impact = calculation?.maximum_impact_value ?? 0;
    const likelihood = calculation?.likelihood_value ?? 0;

    if (!lookups.riskMatrix.length || !impact || !likelihood) {
        return NO_RISK_COLOUR;
    }

    const cell = lookups.riskMatrix.find(
        matrixCell => matrixCell.impact_value === impact && matrixCell.likelihood_value === likelihood
    );

    return (cell && lookups.riskClasses.get(cell.risk_class_id)?.color) ?? NO_RISK_COLOUR;
}


/** Router commands for a risk assessment page, kept inside the list's own context. */
export function riskAssessmentPageCommands(
    context: RiskAssessmentListContext,
    scope: RiskAssessmentListScope,
    action: RiskAssessmentPageAction,
    assessmentId: number
): (string | number)[] {
    switch (context) {
        case 'RISK':
            return ['/isms/risks', scope.riskId, 'risk-assessments', action, assessmentId];
        case 'OBJECT':
            return ['/isms/objects', scope.objectId, 'risk-assessments', action, assessmentId];
        case 'GROUP':
            return ['/isms/object-groups', scope.groupId, 'risk-assessments', action, assessmentId];
        default:
            return ['/isms/risk-assessments', action, assessmentId];
    }
}


/** The add page for the list's context, with the name it shows as the parent. */
export function riskAssessmentAddNavigation(
    scope: RiskAssessmentListScope,
    riskName: string,
    objectGroupName: string
): RiskAssessmentNavigation {
    if (scope.objectId) {
        return { commands: ['/isms/objects', scope.objectId, 'risk-assessments', 'add'] };
    }
    if (scope.riskId) {
        return { commands: ['/isms/risks', scope.riskId, 'risk-assessments', 'add'], state: { riskName } };
    }
    if (scope.groupId) {
        return {
            commands: ['/isms/object-groups', scope.groupId, 'risk-assessments', 'add'],
            state: { objectGroupName }
        };
    }

    return { commands: ['/isms/risk-assessments/add'] };
}


export function buildRiskAssessmentColumns(templates: RiskAssessmentColumnTemplates): Column[] {
    const centred = { 'text-align': 'center' };
    const scoreColumn = { width: '170px', 'text-align': 'center' };

    return [
        { display: 'Risk', name: 'risk', data: 'risk_id', template: templates.risk, style: centred },
        {
            display: 'Risk before treatment', name: 'risk_before', data: 'public_id',
            template: templates.before, style: scoreColumn
        },
        {
            display: 'Risk after treatment', name: 'risk_after', data: 'public_id',
            template: templates.after, style: scoreColumn
        },
        {
            display: 'Implementation state', name: 'implementation_status', data: 'implementation_status',
            template: templates.implementation, style: centred
        },
        {
            display: 'Responsible', name: 'responsible', data: 'responsible_persons_id',
            template: templates.responsible, style: centred
        },
        {
            display: 'Actions', name: 'actions', data: 'public_id', fixed: true,
            template: templates.actions, style: { width: '140px', 'text-align': 'center' }
        }
    ];
}
