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

export const RISK_ASSESSMENT_RIGHTS = {
    view: 'base.isms.riskAssessment.view',
    add: 'base.isms.riskAssessment.add',
    edit: 'base.isms.riskAssessment.edit',
    delete: 'base.isms.riskAssessment.delete',
} as const;

/** Each step of the configuration wizard shows itself with one of these. */
export const ISMS_CONFIGURE_RIGHTS: readonly string[] = [
    'base.isms.protectionGoal.view',
    'base.isms.riskClass.view',
    'base.isms.likelihood.view',
    'base.isms.impactCategory.view',
    'base.isms.impact.view',
    'base.isms.riskMatrix.view',
];

/** Each of these opens a card on the ISMS overview. */
export const ISMS_AREA_RIGHTS: readonly string[] = [
    ...ISMS_CONFIGURE_RIGHTS,
    'base.isms.threat.view',
    'base.isms.vulnerability.view',
    'base.isms.risk.view',
    'base.isms.controlMeasure.view',
    'base.isms.report.view',
];

/** The risk assessment page loads these lists, so opening it needs every one of them. */
export const RISK_ASSESSMENT_PAGE_RIGHTS: readonly string[] = [
    'base.isms.risk.view',
    'base.isms.impactCategory.view',
    'base.isms.impact.view',
    'base.isms.likelihood.view',
    'base.isms.riskMatrix.view',
    'base.isms.riskClass.view',
    'base.isms.controlMeasure.view',
    'base.isms.controlMeasureAssignment.view',
    'base.framework.objectGroup.view',
];

/** The duplicate dialog lists risks, object groups and types to copy to. */
export const RISK_ASSESSMENT_DUPLICATE_RIGHTS: readonly string[] = [
    RISK_ASSESSMENT_RIGHTS.add,
    'base.isms.risk.view',
    'base.framework.objectGroup.view',
    'base.framework.type.view',
];

/** The risk form offers threats, vulnerabilities and protection goals to pick from. */
export const RISK_PAGE_RIGHTS: readonly string[] = [
    'base.isms.threat.view',
    'base.isms.vulnerability.view',
    'base.isms.protectionGoal.view',
];

/** The option manager dialog lists, adds, edits and deletes options. */
export const MANAGE_OPTION_RIGHTS: readonly string[] = [
    'base.framework.extendableOption.view',
    'base.framework.extendableOption.add',
    'base.framework.extendableOption.edit',
    'base.framework.extendableOption.delete',
];

/** The control assignment list names each assignment's control and risk assessment. */
export const CONTROL_ASSIGNMENT_LIST_RIGHTS: readonly string[] = [
    'base.isms.controlMeasureAssignment.view',
    'base.isms.controlMeasure.view',
    RISK_ASSESSMENT_RIGHTS.view,
];
