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
import { LocationTreeSearchNode } from '../services/location.service';
import { collectLocationIdsByName } from './location-tree-match.util';
/* ------------------------------------------------------------------------------------------------------------------ */

const node = (public_id: number, name: string, children: LocationTreeSearchNode[] = []): LocationTreeSearchNode => ({
    public_id, name, children, parent: 0, object_id: 0, icon: ''
});

describe('collectLocationIdsByName()', () => {
    it('keeps the matches and drops the parent chain', () => {
        const tree = [node(1, 'Root', [node(5, 'Hesse', [node(24, 'Site #24 - Fulda')])])];

        expect(collectLocationIdsByName(tree, 'fulda')).toEqual([24]);
    });

    it('matches case-insensitively and as a literal', () => {
        const tree = [node(1, 'Root', [node(7, 'Rack (A.1)'), node(8, 'Rack A11')])];

        expect(collectLocationIdsByName(tree, 'rack (a.1)')).toEqual([7]);
    });

    it('keeps a parent whose own name also matches', () => {
        const tree = [node(2, 'Fulda', [node(24, 'Fulda Room 1')])];

        expect(collectLocationIdsByName(tree, 'fulda').sort()).toEqual([2, 24]);
    });

    it('answers no ids for an empty or missing tree', () => {
        expect(collectLocationIdsByName([], 'fulda')).toEqual([]);
        expect(collectLocationIdsByName(undefined, 'fulda')).toEqual([]);
    });
});
