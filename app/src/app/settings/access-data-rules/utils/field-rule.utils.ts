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
import { FieldProtectionRow } from '../models/field-protection.model';
import {
    AUDIT_FLAG,
    FIELD_RULE_VALUE_MODES,
    FieldRule,
    FieldRuleChoiceOption,
    FieldRuleFieldOption,
    FieldRulePayload,
    FieldRuleSetRowValue,
    FieldRuleTrigger,
    FieldRuleTriggerValue,
    FieldRuleTypeField,
    FieldRuleValue,
    FieldRuleValueMode,
    FieldRuleValueModeOption,
    RULE_TOKEN_NOW,
    RULE_TOKEN_USER_PERSON
} from '../models/field-rule.model';
import { AllTypes } from '../models/scope-role.model';
import { isAllTypes } from './scope-role.utils';
import { webLinkProblem } from 'src/app/core/utils/web-link.util';
import { ICON_FIELD_KIND } from 'src/app/core/utils/icon-value.util';
/* ------------------------------------------------------------------------------------------------------------------ */

const NOW_KINDS: ReadonlySet<string> = new Set(['date', 'text', 'textarea']);
const PERSON_KINDS: ReadonlySet<string> = new Set(['person', 'multiple_person']);
const NUMBER_KINDS: ReadonlySet<string> = new Set(['number', 'ref']);
const LINK_KIND = 'link';

/** Built once per kind group, so a select gets the same list on every check. */
const MODES_BY_GROUP: Readonly<Record<'now' | 'person' | 'other', readonly FieldRuleValueModeOption[]>> = {
    now: FIELD_RULE_VALUE_MODES.filter(option => option.mode !== 'user_person'),
    person: FIELD_RULE_VALUE_MODES.filter(option => option.mode !== 'now'),
    other: FIELD_RULE_VALUE_MODES.filter(option => option.mode === 'literal' || option.mode === 'empty')
};


/** The fields every one of the Types carries, once by name. */
export function commonFields(rows: readonly FieldProtectionRow[], typeIds: readonly number[]): FieldRuleFieldOption[] {
    if (!typeIds.length) {
        return [];
    }

    const byName = new Map<string, { option: FieldRuleFieldOption; types: Set<number> }>();

    for (const row of rows) {
        const entry = byName.get(row.name) ?? { option: { name: row.name, label: row.label, kind: row.kind }, types: new Set() };

        row.reach.forEach(typeId => entry.types.add(typeId));
        byName.set(row.name, entry);
    }

    return [...byName.values()]
        .filter(entry => typeIds.every(typeId => entry.types.has(typeId)))
        .map(entry => entry.option)
        .sort((left, right) => left.label.localeCompare(right.label));
}


/** Fields a rule may fill; an icon is only ever uploaded. */
export function fillableFields(options: readonly FieldRuleFieldOption[]): FieldRuleFieldOption[] {
    return options.filter(option => option.kind !== ICON_FIELD_KIND);
}


export function valueModesFor(kind: string | undefined): readonly FieldRuleValueModeOption[] {
    if (kind && NOW_KINDS.has(kind)) {
        return MODES_BY_GROUP.now;
    }

    return kind && PERSON_KINDS.has(kind) ? MODES_BY_GROUP.person : MODES_BY_GROUP.other;
}


export function triggerToValue(trigger: FieldRuleTrigger | null): FieldRuleTriggerValue {
    if (!trigger) {
        return { mode: 'fields', fields: [], fieldClass: null };
    }

    if ('changed' in trigger) {
        return { mode: 'fields', fields: [...trigger.changed], fieldClass: null };
    }

    return 'class' in trigger.changed_any
        ? { mode: 'class', fields: [], fieldClass: trigger.changed_any.class }
        : { mode: 'audit', fields: [], fieldClass: null };
}


/** Null while the trigger is incomplete. */
export function valueToTrigger(value: FieldRuleTriggerValue): FieldRuleTrigger | null {
    switch (value.mode) {
        case 'fields':
            return value.fields.length ? { changed: [...value.fields] } : null;
        case 'audit':
            return { changed_any: { flag: AUDIT_FLAG } };
        case 'class':
            return value.fieldClass ? { changed_any: { class: value.fieldClass } } : null;
    }
}


export function ruleValueToRow(field: string, value: FieldRuleValue): FieldRuleSetRowValue {
    if (value === null) {
        return { field, mode: 'empty', value: '' };
    }

    if (value === RULE_TOKEN_NOW) {
        return { field, mode: 'now', value: '' };
    }

    if (value === RULE_TOKEN_USER_PERSON) {
        return { field, mode: 'user_person', value: '' };
    }

    return { field, mode: 'literal', value: Array.isArray(value) ? value.join(', ') : String(value) };
}


/** Undefined when a literal does not fit the field's kind. */
export function rowToRuleValue(row: FieldRuleSetRowValue, kind: string | undefined): FieldRuleValue | undefined {
    const tokens: Record<Exclude<FieldRuleValueMode, 'literal'>, FieldRuleValue> = {
        empty: null,
        now: RULE_TOKEN_NOW,
        user_person: RULE_TOKEN_USER_PERSON
    };

    if (row.mode !== 'literal') {
        return tokens[row.mode];
    }

    const text = String(row.value ?? '').trim();

    if (!text) {
        return undefined;
    }

    if (kind === 'checkbox') {
        return text === 'true';
    }

    if (kind && PERSON_KINDS.has(kind)) {
        const ids = text.split(',').map(id => Number(id.trim()));

        if (ids.some(id => !Number.isInteger(id) || id < 1)) {
            return undefined;
        }

        return ids.length === 1 ? ids[0] : ids;
    }

    if (kind && NUMBER_KINDS.has(kind)) {
        const number = Number(text);

        return Number.isFinite(number) ? number : undefined;
    }

    if (kind === LINK_KIND) {
        return webLinkProblem(text) ? undefined : text;
    }

    return text;
}


/** Keys that differ from the stored rule; the name never changes. */
export function getFieldRuleChanges(stored: FieldRule, payload: FieldRulePayload): Partial<Omit<FieldRulePayload, 'name'>> {
    const changes: Partial<Omit<FieldRulePayload, 'name'>> = {};

    if (payload.description !== stored.description) {
        changes.description = payload.description;
    }

    if (payload.active !== stored.active) {
        changes.active = payload.active;
    }

    if (!isSameTypes(payload.types, stored.types)) {
        changes.types = payload.types;
    }

    if (canonical(payload.when) !== canonical(stored.when)) {
        changes.when = payload.when;
    }

    if (canonical(payload.unless) !== canonical(stored.unless)) {
        changes.unless = payload.unless;
    }

    if (canonical(payload.set) !== canonical(stored.set)) {
        changes.set = payload.set;
    }

    return changes;
}


export function describeTrigger(
    trigger: FieldRuleTrigger | null,
    fieldLabels: ReadonlyMap<string, string>,
    classLabels: ReadonlyMap<string, string>
): string {
    if (!trigger) {
        return '';
    }

    if ('changed' in trigger) {
        const fields = trigger.changed.map(name => fieldLabels.get(name) ?? name).join(', ');

        return trigger.changed.length > 1 ? `One of ${fields} changes` : `${fields} changes`;
    }

    if ('class' in trigger.changed_any) {
        const fieldClass = trigger.changed_any.class;

        return `Any field of the class ${classLabels.get(fieldClass) ?? fieldClass} changes`;
    }

    return 'Any audit-relevant field changes';
}


export function describeRuleValue(value: FieldRuleValue): string {
    if (value === null) {
        return 'empty';
    }

    if (value === RULE_TOKEN_NOW) {
        return 'the time of the change';
    }

    if (value === RULE_TOKEN_USER_PERSON) {
        return 'the person of the user';
    }

    if (typeof value === 'boolean') {
        return value ? 'checked' : 'not checked';
    }

    return Array.isArray(value) ? value.join(', ') : `"${value}"`;
}


export function describeSet(set: FieldRule['set'], fieldLabels: ReadonlyMap<string, string>): string[] {
    return Object.entries(set).map(([name, value]) => `${fieldLabels.get(name) ?? name} = ${describeRuleValue(value)}`);
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function isSameTypes(left: number[] | AllTypes, right: number[] | AllTypes): boolean {
    if (isAllTypes(left) || isAllTypes(right)) {
        return left === right;
    }

    return left.length === right.length && left.every(typeId => right.includes(typeId));
}


/** Order-free JSON, so a reordered list or object compares equal. */
function canonical(value: unknown): string {
    return JSON.stringify(normalize(value));
}


function normalize(value: unknown): unknown {
    if (Array.isArray(value)) {
        return value.map(normalize).sort((left, right) => JSON.stringify(left).localeCompare(JSON.stringify(right)));
    }

    if (value && typeof value === 'object') {
        return Object.fromEntries(Object.entries(value).sort(([left], [right]) => left.localeCompare(right))
            .map(([key, entry]) => [key, normalize(entry)]));
    }

    return value ?? null;
}


/** The options of the select / radio fields, by name; a name on several Types offers the options of all. */
export function choiceOptionsByField(typeFields: readonly FieldRuleTypeField[]): Map<string, FieldRuleChoiceOption[]> {
    const choices = new Map<string, FieldRuleChoiceOption[]>();

    for (const field of typeFields) {
        if ((field.type !== 'select' && field.type !== 'radio') || !field.options?.length) {
            continue;
        }

        const known = choices.get(field.name) ?? [];
        const added = field.options
            .filter(option => option.name && !known.some(entry => entry.name === option.name))
            .map(option => ({ name: option.name, label: option.label || option.name }));

        choices.set(field.name, [...known, ...added]);
    }

    return choices;
}
