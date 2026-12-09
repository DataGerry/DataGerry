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
import { PersonSelectorNarrowing } from '../../../models/person-field-usage';
import { describePersonSelectorConflicts } from './person-selector-narrowing.util';

describe('describePersonSelectorConflicts', () => {

    const narrowing: PersonSelectorNarrowing = { name: 'owner', label: 'Owner', becomesSingle: true, droppedKinds: [] };

    it('is safe when no object holds several', () => {
        expect(describePersonSelectorConflicts(narrowing, { objects_with_several: [], hidden_count: 0, kinds_used: [] }))
            .toEqual([]);
    });

    it('names the visible objects and counts the hidden ones', () => {
        const [problem] = describePersonSelectorConflicts(
            narrowing,
            { objects_with_several: [501, 502], hidden_count: 3, kinds_used: [] }
        );

        expect(problem).toContain('objects 501, 502 and 3 objects you cannot see hold several');
    });

    it('reports a conflict when only hidden objects hold several', () => {
        const [problem] = describePersonSelectorConflicts(
            narrowing,
            { objects_with_several: [], hidden_count: 1, kinds_used: [] }
        );

        expect(problem).toContain('1 object you cannot see holds several');
    });
});
