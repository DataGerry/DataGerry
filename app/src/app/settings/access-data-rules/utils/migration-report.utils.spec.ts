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

* You should have received a copy of the GNU Affero General Public License
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { MigrationLabels, MigrationReport } from '../models/migration-report.model';
import { buildMigrationRows, buildRightsRows, migrationTypeIds } from './migration-report.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const LABELS: MigrationLabels = { types: new Map(), groups: new Map([[3, 'Operators']]) };


describe('migration-report.utils', () => {
    it('reads a report holding only the access rights part', () => {
        const report: MigrationReport = {
            rights: {
                started_at: { $date: 0 },
                completed_at: { $date: 1 },
                groups: [
                    { group_id: 3, granted: ['base.access.view'] },
                    { group_id: 9, granted: ['base.access.view'] }
                ]
            }
        };

        expect(buildMigrationRows(report, LABELS)).toEqual([]);
        expect(migrationTypeIds(report)).toEqual([]);
        expect(buildRightsRows(report, LABELS)).toEqual([
            { group_id: 3, groupLabel: 'Operators', granted: 'base.access.view' },
            { group_id: 9, groupLabel: 'Group 9', granted: 'base.access.view' }
        ]);
    });

    it('answers no rights rows when the rights part is null', () => {
        expect(buildRightsRows({ rights: null }, LABELS)).toEqual([]);
    });
});
