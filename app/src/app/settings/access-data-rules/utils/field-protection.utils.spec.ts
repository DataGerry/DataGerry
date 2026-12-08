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
import { FieldProtectionRow } from '../models/field-protection.model';
import { fieldClassLabel, matchesFieldClassFieldOption, toFieldClassFieldOptions } from './field-protection.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

function row(extra: Partial<FieldProtectionRow>): FieldProtectionRow {
    return {
        source: 'type',
        source_id: 3,
        source_name: 'Server',
        name: 'price',
        label: 'Price',
        kind: 'number',
        protection: null,
        audit_relevant: false,
        required: false,
        regex: null,
        reach: [3],
        ...extra
    };
}


describe('field-protection.utils', () => {
    const typeLabels = new Map([[3, 'Server'], [4, 'Switch']]);

    it('offers only the fields without a class, named at their source', () => {
        const options = toFieldClassFieldOptions([
            row({}),
            row({ name: 'serial', label: 'Serial', protection: 'Finance data' }),
            row({ source: 'template', source_id: 9, source_name: 'Network', name: 'ip', label: 'IP', reach: [3, 4] })
        ], typeLabels);

        expect(options.map(option => [option.key, option.label, option.detail])).toEqual([
            ['template:9:ip', 'IP (Network)', 'ip · Section template: Network; on Server, Switch'],
            ['type:3:price', 'Price (Server)', 'price · Type: Server']
        ]);
        expect(options[0].ref).toEqual({ source: 'template', source_id: 9, name: 'ip' });
    });

    it('searches the label and the detail', () => {
        const [option] = toFieldClassFieldOptions([row({ source: 'template', reach: [4] })], typeLabels);

        expect(matchesFieldClassFieldOption('switch', option)).toBeTrue();
        expect(matchesFieldClassFieldOption('rack', option)).toBeFalse();
    });

    it('shows the class name itself, and System for the server class', () => {
        expect(fieldClassLabel('Finance data')).toBe('Finance data');
        expect(fieldClassLabel('system')).toBe('System');
        expect(fieldClassLabel(null)).toBe('');
    });
});
