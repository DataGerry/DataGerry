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
import {
    SCOPE_VALUE_MESSAGES,
    ScopeCatalogue,
    ScopeCondition,
    ScopeFieldOption,
    ScopeTypeFields
} from '../models/scope-condition.model';
import {
    conditionToRow,
    createScopeRowForm,
    rowsToScope,
    takesMe,
    takesNow,
    tokensFor,
    valueShapeOf
} from './scope-condition.utils';
import { describeScope } from './scope-describe.utils';
import { buildScopeFieldOptions } from './scope-field-options.utils';
import { scopeListProblem, scopeTargetProblem, scopeValueProblem } from './scope-value.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const CATALOGUE: ScopeCatalogue = {
    operators: ['equals', 'not_equals', 'in', 'not_in', 'contains', 'starts_with', 'lt', 'lte', 'gt', 'gte', 'between',
        'exists', 'is_empty'],
    kind_operators: {
        text: ['equals', 'not_equals', 'in', 'not_in', 'contains', 'starts_with', 'exists', 'is_empty'],
        select: ['equals', 'not_equals', 'in', 'not_in', 'exists', 'is_empty'],
        number: ['equals', 'not_equals', 'in', 'not_in', 'lt', 'lte', 'gt', 'gte', 'between', 'exists', 'is_empty'],
        date: ['equals', 'not_equals', 'lt', 'lte', 'gt', 'gte', 'between', 'exists', 'is_empty'],
        checkbox: ['equals', 'not_equals', 'exists', 'is_empty'],
        person: ['equals', 'not_equals', 'in', 'not_in', 'exists', 'is_empty'],
        'person-multiple': ['contains', 'exists', 'is_empty'],
        user: ['equals', 'not_equals', 'in', 'not_in', 'exists', 'is_empty'],
        datetime: ['equals', 'not_equals', 'lt', 'lte', 'gt', 'gte', 'between', 'exists', 'is_empty']
    },
    multiple_person_kind: 'person-multiple',
    no_value_operators: ['exists', 'is_empty'],
    list_operators: ['in', 'not_in'],
    pair_operators: ['between'],
    blocks: ['within', 'in_network', 'related_to'],
    related_to_filter: 'relation',
    tokens: ['person', 'groups', 'me'],
    token_operators: ['equals', 'in', 'contains'],
    person_tokens: ['person', 'groups'],
    me_operators: ['equals', 'in'],
    object_keys: [
        { name: 'author_id', label: 'Author', kind: 'user' },
        { name: 'editor_id', label: 'Last editor', kind: 'user' },
        { name: 'creation_time', label: 'Created', kind: 'datetime' },
        { name: 'last_edit_time', label: 'Last edited', kind: 'datetime' }
    ],
    date_tokens: ['${now}'],
    now_operators: ['lt', 'lte', 'gt', 'gte', 'between'],
    relative_date_key: 'days_ago',
    limits: { conditions: 50, list_values: 1000, text_length: 1000, days_ago: 36500 }
};

function fieldMap(...fields: ScopeFieldOption[]): Map<string, ScopeFieldOption> {
    return new Map(fields.map(field => [field.name, field]));
}

function field(name: string, kind: string, extra: Partial<ScopeFieldOption> = {}): ScopeFieldOption {
    return { name, label: name, kind, options: [], selectable: [], ...extra };
}


describe('scope-condition.utils', () => {

    describe('buildScopeFieldOptions', () => {
        it('keeps comparable fields and drops multi-data, incomparable and conflicting ones', () => {
            const types: ScopeTypeFields[] = [
                {
                    public_id: 1,
                    label: 'Server',
                    fields: [
                        { name: 'size', label: 'Size', type: 'number' },
                        { name: 'secret', type: 'password' },
                        { name: 'port', type: 'number' },
                        { name: 'kind', type: 'text' },
                        { name: 'owners', type: 'person', multiple: true, selectable: ['PERSON'] }
                    ],
                    render_meta: { sections: [{ type: 'multi-data-section', fields: ['port'] }] }
                },
                { public_id: 2, label: 'Switch', fields: [{ name: 'kind', type: 'number' }] }
            ];

            const options = buildScopeFieldOptions(types, CATALOGUE);

            expect(options.map(option => option.name))
                .toEqual(['author_id', 'editor_id', 'creation_time', 'last_edit_time', 'owners', 'size']);
            expect(options.find(option => option.name === 'owners')?.kind).toBe('person-multiple');
            expect(options.find(option => option.name === 'size')?.label).toBe('Size (size)');
        });

        it('offers the object keys first and lets them replace a Type field of the same name', () => {
            const types: ScopeTypeFields[] = [
                { public_id: 1, label: 'Server', fields: [{ name: 'author_id', label: 'Owner', type: 'text' }] }
            ];

            const options = buildScopeFieldOptions(types, CATALOGUE);
            const author = options.find(option => option.name === 'author_id');

            expect(options.length).toBe(4);
            expect(author).toEqual(jasmine.objectContaining({ label: 'Author', kind: 'user', objectKey: true }));
        });
    });

    describe('valueShapeOf and tokensFor', () => {
        it('reads the value shape from the catalogue', () => {
            expect(valueShapeOf('exists', CATALOGUE)).toBe('none');
            expect(valueShapeOf('in', CATALOGUE)).toBe('list');
            expect(valueShapeOf('between', CATALOGUE)).toBe('pair');
            expect(valueShapeOf('gte', CATALOGUE)).toBe('single');
        });

        it('offers a token only on a person field selecting its kind', () => {
            const owner = field('owner', 'person', { selectable: ['PERSON'] });

            expect(tokensFor(owner, 'equals', CATALOGUE)).toEqual(['person']);
            expect(tokensFor(owner, 'not_equals', CATALOGUE)).toEqual([]);
            expect(tokensFor(field('host', 'text'), 'equals', CATALOGUE)).toEqual([]);
        });

        it('never offers "me" to a person selector', () => {
            const owner = field('owner', 'person', { selectable: ['PERSON', 'PERSON_GROUP'] });

            expect(tokensFor(owner, 'equals', CATALOGUE)).toEqual(['person', 'groups']);
        });

        it('offers "me" on user keys and "now" on dates only with their operators', () => {
            expect(takesMe(field('author_id', 'user'), 'in', CATALOGUE)).toBeTrue();
            expect(takesMe(field('author_id', 'user'), 'not_equals', CATALOGUE)).toBeFalse();
            expect(takesMe(field('host', 'text'), 'equals', CATALOGUE)).toBeFalse();
            expect(takesNow(field('creation_time', 'datetime'), 'lt', CATALOGUE)).toBeTrue();
            expect(takesNow(field('bought', 'date'), 'between', CATALOGUE)).toBeTrue();
            expect(takesNow(field('bought', 'date'), 'equals', CATALOGUE)).toBeFalse();
        });
    });

    describe('object keys, me and now', () => {
        const author = field('author_id', 'user', { objectKey: true });
        const created = field('creation_time', 'datetime', { objectKey: true });
        const fields = fieldMap(author, created);

        it('sends me, now and a range until now', () => {
            const mine = createScopeRowForm();
            mine.patchValue({ field: 'author_id', op: 'equals', valueMode: 'me' });

            const recent = createScopeRowForm();
            recent.patchValue({ field: 'creation_time', op: 'lt', valueMode: 'now' });

            const range = createScopeRowForm();
            range.patchValue({ field: 'creation_time', op: 'between', valueMode: 'now', value: '2026-01-01' });

            expect(rowsToScope([mine.getRawValue(), recent.getRawValue(), range.getRawValue()], fields, CATALOGUE)).toEqual([
                { field: 'author_id', op: 'equals', value: { user: 'me' } },
                { field: 'creation_time', op: 'lt', value: '${now}' },
                { field: 'creation_time', op: 'between', value: ['2026-01-01', '${now}'] }
            ]);
        });

        it('sends user ids as numbers and refuses text', () => {
            const listed = createScopeRowForm();
            listed.patchValue({ field: 'author_id', op: 'in', listOptions: ['3', '7'] });

            expect(rowsToScope([listed.getRawValue()], fields, CATALOGUE))
                .toEqual([{ field: 'author_id', op: 'in', value: [3, 7] }]);
            expect(scopeValueProblem('anna', 'user', CATALOGUE)).toBe(SCOPE_VALUE_MESSAGES.notAUserId);
        });

        it('refuses now with an operator that does not take it', () => {
            const row = createScopeRowForm();
            row.patchValue({ field: 'creation_time', op: 'equals', valueMode: 'now' });

            expect(rowsToScope([row.getRawValue()], fields, CATALOGUE)).toBeNull();
        });

        it('reads me and now back into rows', () => {
            expect(conditionToRow({ field: 'author_id', op: 'in', value: { user: 'me' } }, CATALOGUE).getRawValue().valueMode)
                .toBe('me');

            const range = conditionToRow(
                { field: 'creation_time', op: 'between', value: ['2026-01-01', '${now}'] }, CATALOGUE
            ).getRawValue();

            expect([range.valueMode, range.value]).toEqual(['now', '2026-01-01']);
        });

        it('describes the object keys by their labels, me and now', () => {
            expect(describeScope([
                { field: 'author_id', op: 'equals', value: { user: 'me' } },
                { field: 'last_edit_time', op: 'lt', value: '${now}' }
            ])).toBe('Author is me; Last edited is less than now');
        });
    });

    describe('rowsToScope', () => {
        it('builds field and block conditions', () => {
            const size = createScopeRowForm();
            size.patchValue({ field: 'size', op: 'between', value: '4', upper: '16' });

            const flag = createScopeRowForm();
            flag.patchValue({ field: 'active', op: 'equals', value: 'false' });

            const related = createScopeRowForm('related_to');
            related.patchValue({ target: '12', relation: '3' });

            const network = createScopeRowForm('in_network');
            network.patchValue({ target: '10.0.0.0/8' });

            const scope = rowsToScope(
                [size.getRawValue(), flag.getRawValue(), related.getRawValue(), network.getRawValue()],
                fieldMap(field('size', 'number'), field('active', 'checkbox')),
                CATALOGUE
            );

            expect(scope).toEqual([
                { field: 'size', op: 'between', value: ['4', '16'] },
                { field: 'active', op: 'equals', value: false },
                { related_to: 12, relation: 3 } as ScopeCondition,
                { in_network: '10.0.0.0/8' }
            ]);
        });

        it('reads typed list values without blanks and relative dates as days_ago', () => {
            const hosts = createScopeRowForm();
            hosts.patchValue({ field: 'host', op: 'in', listOptions: ['a', '', ' b '] });

            const changed = createScopeRowForm();
            changed.patchValue({ field: 'changed', op: 'gte', valueMode: 'days_ago', value: '30' });

            const scope = rowsToScope(
                [hosts.getRawValue(), changed.getRawValue()],
                fieldMap(field('host', 'text'), field('changed', 'date')),
                CATALOGUE
            );

            expect(scope).toEqual([
                { field: 'host', op: 'in', value: ['a', 'b'] },
                { field: 'changed', op: 'gte', value: { days_ago: 30 } }
            ]);
        });

        it('answers null while a row is incomplete or the list is empty', () => {
            const missingValue = createScopeRowForm();
            missingValue.patchValue({ field: 'size', op: 'gte' });

            const badId = createScopeRowForm('within');
            badId.patchValue({ target: '0' });

            const fields = fieldMap(field('size', 'number'));

            expect(rowsToScope([missingValue.getRawValue()], fields, CATALOGUE)).toBeNull();
            expect(rowsToScope([badId.getRawValue()], fields, CATALOGUE)).toBeNull();
            expect(rowsToScope([], fields, CATALOGUE)).toBeNull();
        });
    });

    describe('value problems', () => {
        it('refuses a NUL character in any typed value', () => {
            expect(scopeValueProblem('a\u0000', 'text', CATALOGUE)).toBe(SCOPE_VALUE_MESSAGES.nul);
            expect(scopeListProblem(['ok', '\u0000'], 'text', CATALOGUE)).toBe(SCOPE_VALUE_MESSAGES.nul);
            expect(scopeTargetProblem('10.0.0.0/8\u0000')).toBe(SCOPE_VALUE_MESSAGES.nul);
        });

        it('reads numbers as the server casts them', () => {
            for (const accepted of ['1e3', '-9223372036854775807', '9223372036854775807', '9.3e18', '1_000', '.5']) {
                expect(scopeValueProblem(accepted, 'number', CATALOGUE)).withContext(accepted).toBe('');
            }

            for (const notANumber of ['nan', 'inf', '\u00b2', '0x10', '1e']) {
                expect(scopeValueProblem(notANumber, 'number', CATALOGUE)).withContext(notANumber)
                    .toBe(SCOPE_VALUE_MESSAGES.notANumber);
            }

            for (const tooLarge of ['9223372036854775808', '-9223372036854775808', '1e19', '1e999']) {
                expect(scopeValueProblem(tooLarge, 'number', CATALOGUE)).withContext(tooLarge)
                    .toBe(SCOPE_VALUE_MESSAGES.tooLarge);
            }
        });

        it('caps object ids at int64 and names the refused list value', () => {
            expect(scopeValueProblem('9223372036854775808', 'ref', CATALOGUE)).toBe(SCOPE_VALUE_MESSAGES.tooLarge);
            expect(scopeTargetProblem('9223372036854775808')).toBe(SCOPE_VALUE_MESSAGES.tooLarge);
            expect(scopeTargetProblem('9007199254740993')).toBe(SCOPE_VALUE_MESSAGES.idTooLarge);
            expect(scopeTargetProblem('9007199254740991')).toBe('');
            expect(scopeListProblem(['4', 'nan'], 'number', CATALOGUE)).toBe(`"nan": ${SCOPE_VALUE_MESSAGES.notANumber}`);
        });

        it('leaves a row with a refused value incomplete', () => {
            const list = createScopeRowForm();
            list.patchValue({ field: 'size', op: 'in', listOptions: ['4', '1e999'] });

            const range = createScopeRowForm();
            range.patchValue({ field: 'size', op: 'between', value: '1', upper: '9223372036854775808' });

            const text = createScopeRowForm();
            text.patchValue({ field: 'host', op: 'contains', value: 'a\u0000' });

            const within = createScopeRowForm('within');
            within.patchValue({ target: '9223372036854775808' });

            const fields = fieldMap(field('size', 'number'), field('host', 'text'));

            for (const row of [list, range, text, within]) {
                expect(rowsToScope([row.getRawValue()], fields, CATALOGUE)).toBeNull();
            }
        });
    });

    describe('conditionToRow', () => {
        it('round-trips stored conditions, tokens included', () => {
            const fields = fieldMap(field('size', 'number'), field('owner', 'person', { selectable: ['PERSON'] }));
            const stored: ScopeCondition[] = [
                { field: 'owner', op: 'equals', value: { user: 'person' } },
                { field: 'size', op: 'in', value: [4, 16] },
                { within: 7 }
            ];

            const rows = stored.map(condition => conditionToRow(condition, CATALOGUE).getRawValue());

            expect(rowsToScope(rows, fields, CATALOGUE)).toEqual([
                { field: 'owner', op: 'equals', value: { user: 'person' } },
                { field: 'size', op: 'in', value: ['4', '16'] },
                { within: 7 }
            ]);
        });
    });

    describe('describeScope', () => {
        it('summarises every object and conditions', () => {
            expect(describeScope('*')).toBe('Every object');
            expect(describeScope([{ field: 'size', op: 'gte', value: 16 }, { within: 3 }]))
                .toBe('size is at least 16; within location #3');
        });
    });
});
