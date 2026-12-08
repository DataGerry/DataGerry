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
import { FormControl, FormGroup } from '@angular/forms';

import { ALL_OBJECTS_SCOPE, AssignmentScope } from '../models/assignment.model';
import {
    FieldCondition,
    SCOPE_OPERATOR_LABELS,
    SCOPE_VALUE_MESSAGES,
    ScopeCatalogue,
    ScopeCondition,
    ScopeConditionValue,
    ScopeFieldOption,
    ScopeRowForm,
    ScopeRowKind,
    ScopeRowValue,
    ScopeScalar,
    ScopeTypeFields,
    ScopeValueShape,
    USER_TOKEN_LABELS,
    USER_TOKEN_MARKERS
} from '../models/scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const MULTI_DATA_SECTION = 'multi-data-section';
const PERSON_KIND = 'person';
const DATE_KIND = 'date';
const CHECKBOX_KIND = 'checkbox';
const OPTION_KINDS = new Set(['select', 'radio']);
const NUMBER_KIND = 'number';
const REF_KIND = 'ref';
const NUL_CHARACTER = '\u0000';
/** A BSON int64, the widest whole number the server stores. */
const MAX_SCOPE_INTEGER = 2n ** 63n - 1n;
const DIGIT_PART = String.raw`\d(?:_?\d)*`;
/** What Python's float() reads, ASCII digits only; nan and inf are refused anyway. */
const NUMBER_TEXT = new RegExp(
    String.raw`^[+-]?(?:(?:${DIGIT_PART})?\.${DIGIT_PART}|${DIGIT_PART}\.?)(?:[eE][+-]?${DIGIT_PART})?$`
);
const WHOLE_TEXT = /^[+-]?\d+$/;
const ID_TEXT = /^\d+$/;

export function createScopeRowForm(kind: ScopeRowKind = 'field'): ScopeRowForm {
    return new FormGroup({
        kind: new FormControl<ScopeRowKind>(kind, { nonNullable: true }),
        field: new FormControl<string | null>(null),
        op: new FormControl<string | null>(null),
        valueMode: new FormControl<ScopeRowValue['valueMode']>('value', { nonNullable: true }),
        value: new FormControl('', { nonNullable: true }),
        upper: new FormControl('', { nonNullable: true }),
        listOptions: new FormControl<string[]>([], { nonNullable: true }),
        token: new FormControl<string | null>(null),
        target: new FormControl('', { nonNullable: true }),
        relation: new FormControl('', { nonNullable: true })
    });
}


/**
 * The fields of the role's Types a condition may compare, as the backend resolves them: comparable kinds only,
 * no field of a multi-data section, and no field whose Types disagree on its kind.
 */
export function buildScopeFieldOptions(types: ScopeTypeFields[], catalogue: ScopeCatalogue): ScopeFieldOption[] {
    const byName = new Map<string, ScopeFieldOption>();
    const conflicting = new Set<string>();

    for (const type of types) {
        const mdsNames = multiDataFieldNames(type);

        for (const field of type.fields ?? []) {
            const option = toFieldOption(field, catalogue);

            if (!option || mdsNames.has(option.name) || conflicting.has(option.name)) {
                continue;
            }

            const known = byName.get(option.name);

            if (!known) {
                byName.set(option.name, option);
            } else if (known.kind !== option.kind) {
                byName.delete(option.name);
                conflicting.add(option.name);
            } else {
                known.options = [...new Set([...known.options, ...option.options])];
                known.selectable = [...new Set([...known.selectable, ...option.selectable])];
            }
        }
    }

    return [...byName.values()].sort((left, right) => left.label.localeCompare(right.label));
}


export function operatorsFor(field: ScopeFieldOption | undefined, catalogue: ScopeCatalogue): string[] {
    return field ? catalogue.kind_operators[field.kind] ?? [] : [];
}


export function valueShapeOf(op: string | null, catalogue: ScopeCatalogue): ScopeValueShape {
    if (!op || catalogue.no_value_operators.includes(op)) {
        return 'none';
    }

    if (catalogue.list_operators.includes(op)) {
        return 'list';
    }

    return catalogue.pair_operators.includes(op) ? 'pair' : 'single';
}


/** The user tokens the field and operator take; a token replaces the whole value. */
export function tokensFor(field: ScopeFieldOption | undefined, op: string | null, catalogue: ScopeCatalogue): string[] {
    if (!field || !op || !catalogue.token_operators.includes(op) || !isPersonKind(field.kind, catalogue)) {
        return [];
    }

    return catalogue.tokens.filter(token => field.selectable.includes(USER_TOKEN_MARKERS[token]));
}


export function isDateKind(kind: string | undefined): boolean {
    return kind === DATE_KIND;
}


export function isCheckboxKind(kind: string | undefined): boolean {
    return kind === CHECKBOX_KIND;
}


export function isOptionKind(kind: string | undefined): boolean {
    return !!kind && OPTION_KINDS.has(kind);
}


/** Why the server would refuse a typed value of the field kind; '' when it takes it. */
export function scopeValueProblem(input: string | null, kind: string | undefined, catalogue: ScopeCatalogue): string {
    // A cleared select leaves null.
    const raw = input ?? '';

    if (raw.includes(NUL_CHARACTER)) {
        return SCOPE_VALUE_MESSAGES.nul;
    }

    const value = raw.trim();

    if (!value) {
        return '';
    }

    if (kind === NUMBER_KIND) {
        return numberProblem(value);
    }

    return isIdKind(kind, catalogue) && ID_TEXT.test(value) && exceedsScopeInteger(BigInt(value))
        ? SCOPE_VALUE_MESSAGES.tooLarge
        : '';
}


/** The first refused value of a list, named unless it holds a NUL; '' when none. */
export function scopeListProblem(values: string[], kind: string | undefined, catalogue: ScopeCatalogue): string {
    for (const value of values) {
        const problem = scopeValueProblem(value, kind, catalogue);

        if (problem) {
            return problem === SCOPE_VALUE_MESSAGES.nul ? problem : `"${value.trim()}": ${problem}`;
        }
    }

    return '';
}


/** Why the server would refuse the object id or CIDR of a block row; '' when it takes it. */
export function scopeTargetProblem(input: string | null): string {
    // A cleared select leaves null.
    const raw = input ?? '';

    if (raw.includes(NUL_CHARACTER)) {
        return SCOPE_VALUE_MESSAGES.nul;
    }

    const value = raw.trim();

    if (!ID_TEXT.test(value)) {
        return '';
    }

    if (exceedsScopeInteger(BigInt(value))) {
        return SCOPE_VALUE_MESSAGES.tooLarge;
    }

    // An id is sent as a JSON number, which keeps no more digits than this.
    return Number.isSafeInteger(Number(value)) ? '' : SCOPE_VALUE_MESSAGES.idTooLarge;
}


/** The scope the rows describe; null while a row is incomplete. */
export function rowsToScope(
    rows: ScopeRowValue[],
    fields: ReadonlyMap<string, ScopeFieldOption>,
    catalogue: ScopeCatalogue
): ScopeCondition[] | null {
    if (!rows.length) {
        return null;
    }

    const conditions = rows.map(row => toCondition(row, fields, catalogue));

    return conditions.every(condition => condition !== null) ? conditions as ScopeCondition[] : null;
}


export function toCondition(
    row: ScopeRowValue,
    fields: ReadonlyMap<string, ScopeFieldOption>,
    catalogue: ScopeCatalogue
): ScopeCondition | null {
    const target = row.target.trim();

    switch (row.kind) {
        case 'within':
            return toId(target) !== null ? { within: toId(target) as number } : null;

        case 'in_network':
            return target && !scopeTargetProblem(target) ? { in_network: toId(target) ?? target } : null;

        case 'related_to':
            return relatedToCondition(target, row.relation.trim(), catalogue);

        default:
            return fieldCondition(row, fields.get(row.field ?? ''), catalogue);
    }
}


/** A stored condition as an editable row. */
export function conditionToRow(condition: ScopeCondition, catalogue: ScopeCatalogue): ScopeRowForm {
    if ('within' in condition) {
        return patchedRow('within', { target: String(condition.within) });
    }

    if ('in_network' in condition) {
        return patchedRow('in_network', { target: String(condition.in_network) });
    }

    if ('related_to' in condition) {
        const relation = (condition as unknown as Record<string, unknown>)[catalogue.related_to_filter];

        return patchedRow('related_to', {
            target: String(condition.related_to),
            relation: typeof relation === 'number' ? String(relation) : ''
        });
    }

    return patchedRow('field', fieldConditionRow(condition, catalogue));
}


/** A plain-text summary of a scope for lists and confirmations. */
export function describeScope(scope: AssignmentScope, fieldLabels: ReadonlyMap<string, string> = new Map()): string {
    if (scope === ALL_OBJECTS_SCOPE) {
        return 'Every object';
    }

    return scope.map(condition => describeCondition(condition, fieldLabels)).join('; ');
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function toFieldOption(field: unknown, catalogue: ScopeCatalogue): ScopeFieldOption | null {
    if (!isRecord(field) || typeof field['name'] !== 'string' || typeof field['type'] !== 'string') {
        return null;
    }

    const kind = field['type'] === PERSON_KIND && field['multiple'] === true
        ? catalogue.multiple_person_kind
        : field['type'];

    if (!catalogue.kind_operators[kind]) {
        return null;
    }

    const label = typeof field['label'] === 'string' && field['label'].trim() ? field['label'] : field['name'];

    return {
        name: field['name'],
        label: label === field['name'] ? label : `${label} (${field['name']})`,
        kind,
        options: optionNames(field),
        selectable: Array.isArray(field['selectable'])
            ? field['selectable'].filter((marker): marker is string => typeof marker === 'string')
            : []
    };
}


function optionNames(field: Record<string, unknown>): string[] {
    if (!OPTION_KINDS.has(field['type'] as string) || !Array.isArray(field['options'])) {
        return [];
    }

    return field['options']
        .map(option => isRecord(option) ? option['name'] : null)
        .filter((name): name is string => typeof name === 'string');
}


function multiDataFieldNames(type: ScopeTypeFields): Set<string> {
    const names = new Set<string>();

    for (const section of type.render_meta?.sections ?? []) {
        if (isRecord(section) && section['type'] === MULTI_DATA_SECTION && Array.isArray(section['fields'])) {
            section['fields'].filter((name): name is string => typeof name === 'string').forEach(name => names.add(name));
        }
    }

    return names;
}


function fieldCondition(
    row: ScopeRowValue,
    field: ScopeFieldOption | undefined,
    catalogue: ScopeCatalogue
): FieldCondition | null {
    if (!field || !row.op) {
        return null;
    }

    const shape = valueShapeOf(row.op, catalogue);

    if (shape === 'none') {
        return { field: field.name, op: row.op };
    }

    if (row.valueMode === 'token') {
        return row.token && tokensFor(field, row.op, catalogue).includes(row.token)
            ? { field: field.name, op: row.op, value: { user: row.token } }
            : null;
    }

    const value = conditionValue(row, field, shape, catalogue);

    return value === null ? null : { field: field.name, op: row.op, value };
}


function conditionValue(
    row: ScopeRowValue,
    field: ScopeFieldOption,
    shape: ScopeValueShape,
    catalogue: ScopeCatalogue
): ScopeConditionValue | null {
    if (shape === 'list') {
        const values = isOptionKind(field.kind)
            ? row.listOptions
            : row.listOptions.map(value => value.trim()).filter(Boolean);
        const scalars = values.map(value => scalarValue(value, field, row, catalogue));

        return scalars.length && scalars.every(scalar => scalar !== null) ? scalars as ScopeScalar[] : null;
    }

    const lower = scalarValue(row.value, field, row, catalogue);

    if (shape === 'single') {
        return lower;
    }

    const upper = scalarValue(row.upper, field, row, catalogue);

    return lower !== null && upper !== null ? [lower, upper] : null;
}


/** Texts go as typed; the server casts them to the field's kind and answers the canonical form. */
function scalarValue(input: string | null, field: ScopeFieldOption, row: ScopeRowValue, catalogue: ScopeCatalogue): ScopeScalar | null {
    // A cleared select leaves null.
    const raw = input ?? '';

    const value = raw.trim();

    if (!value || raw.includes(NUL_CHARACTER)) {
        return null;
    }

    if (isCheckboxKind(field.kind)) {
        return value === 'true';
    }

    if (isDateKind(field.kind) && row.valueMode === 'days_ago') {
        const days = Number(value);

        return Number.isInteger(days) ? { [catalogue.relative_date_key]: days } : null;
    }

    if (scopeValueProblem(value, field.kind, catalogue)) {
        return null;
    }

    return isOptionKind(field.kind) ? raw : value;
}


function relatedToCondition(target: string, relation: string, catalogue: ScopeCatalogue): ScopeCondition | null {
    const objectId = toId(target);

    if (objectId === null || (relation && toId(relation) === null)) {
        return null;
    }

    return relation
        ? { related_to: objectId, [catalogue.related_to_filter]: toId(relation) } as ScopeCondition
        : { related_to: objectId };
}


function fieldConditionRow(condition: FieldCondition, catalogue: ScopeCatalogue): Partial<ScopeRowValue> {
    const row: Partial<ScopeRowValue> = { field: condition.field, op: condition.op };
    const value = condition.value;

    if (value === undefined) {
        return row;
    }

    if (isRecord(value) && typeof value['user'] === 'string') {
        return { ...row, valueMode: 'token', token: value['user'] };
    }

    const values = (Array.isArray(value) ? value : [value]) as ScopeScalar[];
    const isRelative = values.some(item => isRecord(item) && catalogue.relative_date_key in item);
    const texts = values.map(item => scalarText(item, catalogue));

    return {
        ...row,
        valueMode: isRelative ? 'days_ago' : 'value',
        value: texts[0] ?? '',
        upper: texts[1] ?? '',
        listOptions: texts
    };
}


function scalarText(value: ScopeScalar, catalogue: ScopeCatalogue): string {
    if (isRecord(value)) {
        return String(value[catalogue.relative_date_key] ?? '');
    }

    return String(value);
}


function describeCondition(condition: ScopeCondition, fieldLabels: ReadonlyMap<string, string>): string {
    if ('within' in condition) {
        return `within location #${condition.within}`;
    }

    if ('in_network' in condition) {
        return `in network ${condition.in_network}`;
    }

    if ('related_to' in condition) {
        return condition.relation
            ? `related to object #${condition.related_to} by relation #${condition.relation}`
            : `related to object #${condition.related_to}`;
    }

    const label = fieldLabels.get(condition.field) ?? condition.field;
    const operator = SCOPE_OPERATOR_LABELS[condition.op] ?? condition.op;

    return condition.value === undefined
        ? `${label} ${operator}`
        : `${label} ${operator} ${describeValue(condition.value)}`;
}


function describeValue(value: ScopeConditionValue): string {
    if (Array.isArray(value)) {
        return value.map(item => describeValue(item)).join(', ');
    }

    if (isRecord(value)) {
        if (typeof value['user'] === 'string') {
            return USER_TOKEN_LABELS[value['user']]?.toLowerCase() ?? value['user'];
        }

        return `${Object.values(value)[0]} days ago`;
    }

    return String(value);
}


function patchedRow(kind: ScopeRowKind, value: Partial<ScopeRowValue>): ScopeRowForm {
    const row = createScopeRowForm(kind);

    row.patchValue(value);

    return row;
}


function isPersonKind(kind: string, catalogue: ScopeCatalogue): boolean {
    return kind === PERSON_KIND || kind === catalogue.multiple_person_kind;
}


/** Kinds whose values are object ids. */
function isIdKind(kind: string | undefined, catalogue: ScopeCatalogue): boolean {
    return kind === REF_KIND || (!!kind && isPersonKind(kind, catalogue));
}


/** Mirrors the server's cast: a whole text is read exactly, any other text as a float, whole unless it has a dot. */
function numberProblem(value: string): string {
    if (!NUMBER_TEXT.test(value)) {
        return SCOPE_VALUE_MESSAGES.notANumber;
    }

    if (WHOLE_TEXT.test(value)) {
        return exceedsScopeInteger(BigInt(value)) ? SCOPE_VALUE_MESSAGES.tooLarge : '';
    }

    const number = Number(value.replaceAll('_', ''));

    if (!Number.isFinite(number)) {
        return SCOPE_VALUE_MESSAGES.tooLarge;
    }

    return Number.isInteger(number) && !value.includes('.') && exceedsScopeInteger(BigInt(number))
        ? SCOPE_VALUE_MESSAGES.tooLarge
        : '';
}


function exceedsScopeInteger(value: bigint): boolean {
    return value > MAX_SCOPE_INTEGER || value < -MAX_SCOPE_INTEGER;
}


/** Ids beyond 2^53 would lose digits as a JSON number. */
function toId(value: string): number | null {
    return ID_TEXT.test(value) && Number(value) >= 1 && Number.isSafeInteger(Number(value)) ? Number(value) : null;
}


function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}
