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
import { AccessHistoryEntry } from '../models/access-history.model';
import { buildHistoryDiff, describeHistoryDocument, formatHistoryValue, historyKindLabel } from './access-history.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const ENTRY: AccessHistoryEntry = {
    public_id: 10,
    time: { $date: 1795703927750 },
    user_id: 1,
    user_name: 'admin',
    action: 'update',
    kind: 'field_rule',
    document_id: 1,
    before: { active: false, set: { iso_verified_at: '${now}' }, description: null },
    after: { active: true, set: { iso_verified_at: '${now}' }, description: 'Stamp' },
    changed: ['active', 'description'],
    comment: null,
    group_ids: [1, 97902],
    source: 'route'
};


describe('access-history.utils', () => {
    it('formats strings as they are, null as empty and the rest as JSON', () => {
        expect(formatHistoryValue('srv')).toBe('srv');
        expect(formatHistoryValue(null)).toBe('empty');
        expect(formatHistoryValue(undefined)).toBe('empty');
        expect(formatHistoryValue(false)).toBe('false');
        expect(formatHistoryValue({ changed: ['a'] })).toBe('{"changed":["a"]}');
    });


    it('builds one row per changed key', () => {
        expect(buildHistoryDiff(ENTRY)).toEqual([
            { key: 'active', before: 'false', after: 'true' },
            { key: 'description', before: 'empty', after: 'Stamp' }
        ]);
    });


    it('reads a missing side as empty', () => {
        const created: AccessHistoryEntry = { ...ENTRY, action: 'create', before: null, changed: ['active'] };

        expect(buildHistoryDiff(created)).toEqual([{ key: 'active', before: 'empty', after: 'true' }]);
    });


    it('falls back to the raw kind', () => {
        expect(historyKindLabel('field_rule')).toBe('Field Rule');
        expect(historyKindLabel('other')).toBe('other');
    });


    describe('describeHistoryDocument', () => {
        const entry = (patch: Partial<AccessHistoryEntry>): AccessHistoryEntry => ({
            public_id: 1, time: { $date: 0 }, user_id: 1, user_name: 'admin', action: 'update', kind: 'field_rule',
            document_id: 1, before: null, after: null, changed: [], comment: null, group_ids: [], source: 'route',
            ...patch
        });

        it('names a field protection entry by its field and Type', () => {
            const text = describeHistoryDocument(
                entry({ kind: 'field_protection', document_id: 'type:97921:iso_verified' }),
                new Map([[97921, 'server']])
            );

            expect(text).toBe('iso_verified on server');
        });

        it('names other documents by their name and id', () => {
            expect(describeHistoryDocument(entry({ after: { name: 'stamp-iso-review' } }), new Map()))
                .toBe('stamp-iso-review (#1)');
            expect(describeHistoryDocument(entry({ action: 'delete', before: null }), new Map())).toBe('#1');
        });
    });
});
