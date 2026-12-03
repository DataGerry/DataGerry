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
import { FormControl, FormGroup, Validators } from '@angular/forms';

import { ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../models/access-limits.model';
import { AssignmentScope } from '../models/assignment.model';
import { FieldClass } from '../models/field-class.model';
import { AccessRuleRequest, RuleWizardForm, RuleWizardValue } from '../models/rule-wizard.model';
import { ALL_TYPES, SCOPE_ROLE_NAME_MAX_LENGTH, ScopeRolePayload } from '../models/scope-role.model';
import { createCommentControl, withComment } from './access-comment.utils';
import { describeTypes } from './access-types.utils';
import { notBlankValidator } from './access-validators.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

export function createRuleWizardForm(): RuleWizardForm {
    return new FormGroup({
        group_id: new FormControl<number | null>(null, { validators: [Validators.required] }),
        role_name: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, notBlankValidator, Validators.maxLength(SCOPE_ROLE_NAME_MAX_LENGTH)]
        }),
        role_description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        allTypes: new FormControl(false, { nonNullable: true }),
        types: new FormControl<number[]>([], { nonNullable: true }),
        operations: new FormControl<AccessOperation[]>([], { nonNullable: true }),
        allObjects: new FormControl(true, { nonNullable: true }),
        write_regular_fields: new FormControl(false, { nonNullable: true }),
        field_classes: new FormControl<string[]>([], { nonNullable: true }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        comment: createCommentControl()
    });
}


export function describeOperations(operations: readonly AccessOperation[]): string {
    return operations.map(operation => ACCESS_OPERATION_LABELS[operation]).join(', ');
}


export function describeRuleTypes(allTypes: boolean, types: number[], labels: ReadonlyMap<number, string>): string {
    return allTypes ? 'Every Type, including Types created later' : describeTypes(types, labels);
}


/** "View, Edit on Server, Rack", or empty until operations and Types are chosen. */
export function describeAccess(value: RuleWizardValue, labels: ReadonlyMap<number, string>): string {
    const { operations, allTypes, types } = value;

    if (!operations.length || (!allTypes && !types.length)) {
        return '';
    }

    return `${describeOperations(operations)} on ${allTypes ? 'every Type' : describeTypes(types, labels)}`;
}


export function describeFields(writeRegular: boolean, classNames: string[], fieldClasses: readonly FieldClass[]): string {
    const classLabels = new Map(fieldClasses.map(fieldClass => [fieldClass.name, fieldClass.label]));
    const parts = classNames.map(name => classLabels.get(name) ?? name);

    if (writeRegular) {
        parts.unshift('All regular fields');
    }

    return parts.length ? parts.join(', ') : 'No fields; the group may only read them';
}


/** How many members get the rights; empty while the count is unknown. */
export function describeMembers(members: number | null | undefined): string {
    if (members === null || members === undefined) {
        return '';
    }

    if (members === 0) {
        return 'No members yet. Anyone added to the group later gets these rights.';
    }

    return members === 1 ? '1 member gets these rights.' : `${members} members get these rights.`;
}


/** Null until a group and a complete scope exist. */
export function buildRuleRequest(value: RuleWizardValue, scope: AssignmentScope | null): AccessRuleRequest | null {
    if (value.group_id === null || scope === null) {
        return null;
    }

    const role: ScopeRolePayload = {
        name: value.role_name.trim(),
        description: value.role_description,
        types: value.allTypes ? ALL_TYPES : value.types,
        operations: value.operations,
        write_regular_fields: value.write_regular_fields,
        field_classes: value.field_classes
    };

    return withComment({ group_id: value.group_id, role, scope, description: value.description }, value.comment);
}


/** The description and comment do not change what the rule grants, so they stay out of the key. */
export function ruleCheckKey(request: AccessRuleRequest): string {
    return JSON.stringify({ group_id: request.group_id, role: request.role, scope: request.scope });
}
