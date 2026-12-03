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
import { FormArray, FormControl, FormGroup } from '@angular/forms';

import { FieldClass } from './field-class.model';
import { FieldProtectionRow } from './field-protection.model';
import { AllTypes } from './scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The only field flag a trigger may name. */
export const AUDIT_FLAG = 'audit_relevant';

/** The moment of the write: a date field gets the day, a text field the instant. */
export const RULE_TOKEN_NOW = '${now}';
/** The person linked to the writing user. */
export const RULE_TOKEN_USER_PERSON = '${user.person}';

export const FIELD_RULE_NAME_PATTERN = /^[a-z][a-z0-9_-]{0,63}$/;
export const MAX_RULE_SET_FIELDS = 100;

/** One of the named fields changed. */
export interface ChangedFieldsTrigger {
    changed: string[];
}

/** Any field carrying the audit flag, or any field of a field class, changed. */
export interface ChangedAnyTrigger {
    changed_any: { flag: typeof AUDIT_FLAG } | { class: string };
}

export type FieldRuleTrigger = ChangedFieldsTrigger | ChangedAnyTrigger;

export type FieldRuleValue = string | number | boolean | number[] | null;

export interface FieldRule {
    public_id: number;
    /** Lowercase slug, fixed after create. */
    name: string;
    description: string;
    active: boolean;
    types: number[] | AllTypes;
    when: FieldRuleTrigger;
    unless: FieldRuleTrigger | null;
    /** The values the rule writes, by field name. */
    set: Record<string, FieldRuleValue>;
}

export type FieldRulePayload = Omit<FieldRule, 'public_id'>;

/** The check of a rule before saving; `public_id` keeps a stored rule from being compared with itself. */
export type FieldRuleCheckRequest = Partial<FieldRulePayload> & { public_id?: number };

export interface FieldRuleTypeReach {
    type_id: number;
    objects: number;
}

export interface FieldRuleCheckResult {
    rule: FieldRulePayload;
    types: FieldRuleTypeReach[];
    objects: number;
}

/** The kind of a trigger as the editor offers it. */
export type FieldRuleTriggerMode = 'fields' | 'audit' | 'class';

export interface FieldRuleTriggerModeOption {
    mode: FieldRuleTriggerMode;
    label: string;
}

export const FIELD_RULE_TRIGGER_MODES: readonly FieldRuleTriggerModeOption[] = [
    { mode: 'fields', label: 'One of these fields changes' },
    { mode: 'audit', label: 'Any audit-relevant field changes' },
    { mode: 'class', label: 'Any field of a field class changes' }
];

/** How the value a rule writes is entered. */
export type FieldRuleValueMode = 'literal' | 'empty' | 'now' | 'user_person';

export interface FieldRuleValueModeOption {
    mode: FieldRuleValueMode;
    label: string;
}

export const FIELD_RULE_VALUE_MODES: readonly FieldRuleValueModeOption[] = [
    { mode: 'literal', label: 'A fixed value' },
    { mode: 'empty', label: 'Empty' },
    { mode: 'now', label: 'The time of the change' },
    { mode: 'user_person', label: 'The person of the user making the change' }
];

/** A field the rule can name: on every one of its Types, with one kind. */
export interface FieldRuleFieldOption {
    name: string;
    label: string;
    kind: string;
}

export interface FieldRuleTypeOption {
    public_id: number;
    label: string;
}

export interface FieldRuleGroupOption {
    public_id: number;
    label: string;
}

/** An option a select or radio field offers. */
export interface FieldRuleChoiceOption {
    name: string;
    label: string;
}

/** The part of a Type's field definition the editor reads. */
export interface FieldRuleTypeField {
    name: string;
    type: string;
    options?: { name: string; label?: string }[];
}

export interface FieldRuleDialogOptions {
    typeOptions: FieldRuleTypeOption[];
    fieldClasses: FieldClass[];
    /** Every field at its source, with the Types carrying it. */
    fieldRows: FieldProtectionRow[];
    /** The options of every select / radio field, by field name. */
    fieldChoices: ReadonlyMap<string, FieldRuleChoiceOption[]>;
}

export interface FieldRuleTabOptions extends FieldRuleDialogOptions {
    groups: FieldRuleGroupOption[];
}

/** The answer of the editor's check: the reach, or every problem the backend named. */
export type FieldRuleCheckState =
    | { status: 'idle' }
    | { status: 'done'; result: FieldRuleCheckResult }
    | { status: 'invalid'; message: string };

/** One choice of the checkbox literal. */
export interface FieldRuleBooleanOption {
    label: string;
    value: string;
}

export const FIELD_RULE_BOOLEAN_OPTIONS: readonly FieldRuleBooleanOption[] = [
    { label: 'Checked', value: 'true' },
    { label: 'Not checked', value: 'false' }
];

/** A trigger as the editor holds it. */
export interface FieldRuleTriggerValue {
    mode: FieldRuleTriggerMode;
    fields: string[];
    fieldClass: string | null;
}

/** A set row as the editor holds it. */
export interface FieldRuleSetRowValue {
    field: string | null;
    mode: FieldRuleValueMode;
    value: string;
}

/** The editor's payload, or why it cannot be built yet. */
export type FieldRuleBuildResult =
    | { payload: FieldRulePayload; error?: undefined }
    | { payload?: undefined; error: string };

export type FieldRuleTriggerForm = FormGroup<{
    mode: FormControl<FieldRuleTriggerMode>;
    fields: FormControl<string[]>;
    fieldClass: FormControl<string | null>;
}>;

export type FieldRuleSetRowForm = FormGroup<{
    field: FormControl<string | null>;
    mode: FormControl<FieldRuleValueMode>;
    value: FormControl<string>;
}>;

export type FieldRuleForm = FormGroup<{
    name: FormControl<string>;
    description: FormControl<string>;
    active: FormControl<boolean>;
    allTypes: FormControl<boolean>;
    types: FormControl<number[]>;
    when: FieldRuleTriggerForm;
    hasUnless: FormControl<boolean>;
    unless: FieldRuleTriggerForm;
    set: FormArray<FieldRuleSetRowForm>;
    comment: FormControl<string>;
}>;
