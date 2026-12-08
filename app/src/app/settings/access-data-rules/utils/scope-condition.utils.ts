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

import {
    FieldCondition,
    ME_TOKEN,
    SCOPE_NOW_TOKEN,
    ScopeCatalogue,
    ScopeCondition,
    ScopeConditionValue,
    ScopeFieldOption,
    ScopeOption,
    ScopeRowForm,
    ScopeRowKind,
    ScopeRowValue,
    ScopeScalar,
    ScopeValueShape,
    USER_TOKEN_MARKERS
} from '../models/scope-condition.model';
import {
    containsNul,
    isCheckboxKind,
    isDateKind,
    isMeToken,
    isOptionKind,
    isPersonKind,
    isRecord,
    isUserKind,
    scopeTargetProblem,
    scopeValueProblem,
    toId
} from './scope-value.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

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


/** The person tokens the field and operator take; a token replaces the whole value. */
export function tokensFor(field: ScopeFieldOption | undefined, op: string | null, catalogue: ScopeCatalogue): string[] {
    if (!field || !op || !catalogue.token_operators.includes(op) || !isPersonKind(field.kind, catalogue)) {
        return [];
    }

    return (catalogue.person_tokens ?? []).filter(token => field.selectable.includes(USER_TOKEN_MARKERS[token]));
}


/** How a row may give its value: a fixed value, or a token, a relative date or now where the field takes one. */
export function valueModesFor(field: ScopeFieldOption | undefined, op: string | null, catalogue: ScopeCatalogue): ScopeOption[] {
    const shape = valueShapeOf(op, catalogue);

    if (tokensFor(field, op, catalogue).length) {
        return [{ value: 'value', label: 'A fixed value' }, { value: 'token', label: 'The signed-in member' }];
    }

    if (takesMe(field, op, catalogue)) {
        return [{ value: 'value', label: 'A user' }, { value: 'me', label: 'Me, the signed-in user' }];
    }

    if (!isDateKind(field?.kind) || shape === 'list') {
        return [];
    }

    const modes: ScopeOption[] = [{ value: 'value', label: 'A date' }, { value: 'days_ago', label: 'Days before today' }];

    if (takesNow(field, op, catalogue)) {
        modes.push({ value: 'now', label: shape === 'pair' ? 'From a date until now' : 'Now' });
    }

    return modes;
}


/** "Me" stands for the signed-in user on the author and last editor keys. */
export function takesMe(field: ScopeFieldOption | undefined, op: string | null, catalogue: ScopeCatalogue): boolean {
    return !!op && isUserKind(field?.kind) && (catalogue.me_operators ?? []).includes(op)
        && catalogue.tokens.includes(ME_TOKEN);
}


/** "Now" is the moment of the check, on any date and time. */
export function takesNow(field: ScopeFieldOption | undefined, op: string | null, catalogue: ScopeCatalogue): boolean {
    return !!op && isDateKind(field?.kind) && (catalogue.now_operators ?? []).includes(op)
        && (catalogue.date_tokens ?? []).includes(SCOPE_NOW_TOKEN);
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


/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */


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

    if (row.valueMode === 'me') {
        return takesMe(field, row.op, catalogue) ? { field: field.name, op: row.op, value: { user: ME_TOKEN } } : null;
    }

    if (row.valueMode === 'now') {
        return nowCondition(row, field, shape, catalogue);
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


/** Now alone, or a range from a date until now. */
function nowCondition(
    row: ScopeRowValue,
    field: ScopeFieldOption,
    shape: ScopeValueShape,
    catalogue: ScopeCatalogue
): FieldCondition | null {
    if (!row.op || !takesNow(field, row.op, catalogue) || shape === 'list') {
        return null;
    }

    if (shape === 'single') {
        return { field: field.name, op: row.op, value: SCOPE_NOW_TOKEN };
    }

    const from = scalarValue(row.value, field, row, catalogue);

    return from === null ? null : { field: field.name, op: row.op, value: [from, SCOPE_NOW_TOKEN] };
}


/** Texts go as typed; the server casts them to the field's kind and answers the canonical form. */
function scalarValue(input: string | null, field: ScopeFieldOption, row: ScopeRowValue, catalogue: ScopeCatalogue): ScopeScalar | null {
    // A cleared select leaves null.
    const raw = input ?? '';

    const value = raw.trim();

    if (!value || containsNul(raw)) {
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

    if (isUserKind(field.kind)) {
        return toId(value);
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

    if (isMeToken(value)) {
        return { ...row, valueMode: 'me' };
    }

    if (isRecord(value) && typeof value['user'] === 'string') {
        return { ...row, valueMode: 'token', token: value['user'] };
    }

    if (value === SCOPE_NOW_TOKEN) {
        return { ...row, valueMode: 'now' };
    }

    const values = (Array.isArray(value) ? value : [value]) as ScopeScalar[];

    if (values.length === 2 && values[1] === SCOPE_NOW_TOKEN && !isRecord(values[0])) {
        return { ...row, valueMode: 'now', value: scalarText(values[0], catalogue) };
    }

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


function patchedRow(kind: ScopeRowKind, value: Partial<ScopeRowValue>): ScopeRowForm {
    const row = createScopeRowForm(kind);

    row.patchValue(value);

    return row;
}


