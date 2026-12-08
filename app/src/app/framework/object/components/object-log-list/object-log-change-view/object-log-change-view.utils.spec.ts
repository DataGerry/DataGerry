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
import { markRuleChanges, pairByFieldName } from './object-log-change-view.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('object-log-change-view.utils', () => {
    const rule = { rule_id: 1, rule_name: 'stamp-iso-review', before: null, after: '2026-11-26 00:00:00' };

    it('names the rule on the row it wrote', () => {
        const rows = pairByFieldName(
            [{ name: 'iso_verified', value: false }, { name: 'iso_verified_at', value: null }],
            [{ name: 'iso_verified', value: true }, { name: 'iso_verified_at', value: '2026-11-26 00:00:00' }]
        );
        const marked = markRuleChanges(rows, [{ ...rule, field: 'iso_verified_at' }]);

        expect(marked.find(row => row.name === 'iso_verified')?.ruleNames).toEqual([]);
        expect(marked.find(row => row.name === 'iso_verified_at')?.ruleNames).toEqual(['stamp-iso-review']);
    });

    it('adds a row for a rule change on a field without one', () => {
        const marked = markRuleChanges([], [{ ...rule, field: 'iso_verified_at' }]);

        expect(marked.length).toBe(1);
        expect(marked[0]).toEqual(jasmine.objectContaining({
            name: 'iso_verified_at',
            oldEmpty: true,
            newValue: '2026-11-26 00:00:00',
            ruleNames: ['stamp-iso-review']
        }));
    });

    it('marks icon values so the diff shows images instead of their data', () => {
        const icon = 'data:image/png;base64,iVBORw0KGgo=';
        const [row] = pairByFieldName([{ name: 'logo', value: null }], [{ name: 'logo', value: icon }]);

        expect(row.oldIconSrc).toBeNull();
        expect(row.newIconSrc).toBe(icon);
        expect(pairByFieldName([{ name: 'host', value: 'a' }], [{ name: 'host', value: 'b' }])[0].newIconSrc).toBeNull();
    });
});
