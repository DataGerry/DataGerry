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
import { AssignmentGroupOption } from '../models/assignment.model';
import {
    RULE_WIZARD_STEP_TEXTS,
    RuleWizardGroupOption,
    RuleWizardRailContext,
    RuleWizardRailStep,
    RuleWizardStep,
    RuleWizardStepState
} from '../models/rule-wizard.model';
import { SCOPE_ROLE_NAME_MAX_LENGTH } from '../models/scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** At most this many Type names are spelled out; more become a count. */
const NAMED_TYPES_LIMIT = 2;


/** Up to two initials, e.g. "DC" for "Data center". */
export function initialsOf(label: string): string {
    return label
        .split(/[\s_-]+/)
        .filter(Boolean)
        .slice(0, 2)
        .map(word => word.charAt(0).toUpperCase())
        .join('');
}


/** The member count is unknown until it is loaded. */
export function toGroupOption(group: AssignmentGroupOption): RuleWizardGroupOption {
    return {
        public_id: group.public_id,
        label: group.label,
        initials: initialsOf(group.label),
        detail: group.name && group.name !== group.label ? group.name : '',
        members: null
    };
}


/** A step is reachable once every step before it is valid; the review has no summary of its own. */
export function buildRailSteps(order: readonly RuleWizardStep[], context: RuleWizardRailContext): RuleWizardRailStep[] {
    return order.map(step => {
        const isValid = context.isValid(step);
        const reachable = order.filter(prior => prior < step).every(prior => context.isValid(prior));
        const isReview = step === RuleWizardStep.Review;
        let state: RuleWizardStepState = 'todo';

        if (step === context.current) {
            state = 'current';
        } else if (context.attempted.has(step) && !isValid) {
            state = 'error';
        } else if (step < context.furthest && isValid && !isReview) {
            state = 'done';
        }

        const fallback = reachable && state !== 'current' && !isReview ? 'Not set yet' : '';
        const summary = state === 'error' ? context.problem(step) : context.summary(step) || fallback;

        return { step, label: RULE_WIZARD_STEP_TEXTS[step].label, summary, state, reachable };
    });
}


/** Matches a typed search against a group's label and technical name. */
export function matchesGroupSearch(term: string, group: RuleWizardGroupOption): boolean {
    const needle = term.trim().toLowerCase();

    return !needle || group.label.toLowerCase().includes(needle) || group.detail.toLowerCase().includes(needle);
}


/** Proposes a scope role name such as "Data center - Server, Rack view/edit"; empty without a group. */
export function suggestRoleName(groupLabel: string, typeLabels: string[] | 'all', operationLabels: string[]): string {
    const group = groupLabel.trim();

    if (!group) {
        return '';
    }

    let types = '';

    if (typeLabels === 'all') {
        types = 'all Types';
    } else if (typeLabels.length > NAMED_TYPES_LIMIT) {
        types = `${typeLabels.length} Types`;
    } else {
        types = typeLabels.join(', ');
    }

    const operations = operationLabels.map(label => label.toLowerCase()).join('/');
    const rights = [types, operations].filter(Boolean).join(' ');
    const name = rights ? `${group} - ${rights}` : group;

    return name.slice(0, SCOPE_ROLE_NAME_MAX_LENGTH).trim();
}
