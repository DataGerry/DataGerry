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
import { findResettingKindChanges, snapshotFieldKinds } from './field-kind-change.util';

describe('findResettingKindChanges', () => {

    const stored = snapshotFieldKinds([
        { name: 'docs', type: 'text', label: 'Docs' },
        { name: 'site', type: 'link', label: 'Site' },
        { name: 'count', type: 'text', label: 'Count' },
        { name: 'logo', type: 'icon', label: 'Logo' }
    ]);

    it('names fields kept by name whose kind changes to or from a link', () => {
        const changed = findResettingKindChanges(stored, [
            { name: 'docs', type: 'link', label: 'Docs' },
            { name: 'site', type: 'text', label: 'Site' },
            { name: 'count', type: 'number', label: 'Count' }
        ]);

        expect(changed.map(field => field.name)).toEqual(['docs', 'site']);
    });

    it('names fields whose kind changes to or from an icon', () => {
        const changed = findResettingKindChanges(stored, [
            { name: 'count', type: 'icon', label: 'Count' },
            { name: 'logo', type: 'text', label: 'Logo' }
        ]);

        expect(changed.map(field => field.name)).toEqual(['count', 'logo']);
    });

    it('ignores new fields and unchanged kinds', () => {
        expect(findResettingKindChanges(stored, [
            { name: 'docs', type: 'text', label: 'Docs' },
            { name: 'website', type: 'link', label: 'Website' }
        ])).toEqual([]);
    });
});
