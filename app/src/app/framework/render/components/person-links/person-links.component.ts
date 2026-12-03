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
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { RouterLink } from '@angular/router';

import { PersonDisplayEntry, PersonSelection } from '../../../models/person-selector';
import { personDisplayEntry } from '../../../utils/person-selector.util';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-person-links',
    templateUrl: './person-links.component.html',
    styleUrls: ['./person-links.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush,
    imports: [RouterLink]
})
export class PersonLinksComponent {

    /** Selections the reader may see; a bare id is one without a readable selection. */
    public readonly persons = input<ReadonlyArray<PersonSelection | number>>([]);

    public readonly emptyText = input('');

    public readonly entries = computed<PersonDisplayEntry[]>(() =>
        (this.persons() ?? []).map(person => personDisplayEntry(person))
    );
}
