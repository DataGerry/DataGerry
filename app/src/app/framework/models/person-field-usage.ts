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
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { PersonKind } from './person-selector';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Answer of `GET /types/person_field_usage/<type>/<field>`; `objects_with_several` lists at most 20 visible objects. */
export interface PersonFieldUsageResponse {
    objects_with_several: number[];
    hidden_count: number;
    kinds_used: string[];
}


/** The settings of a person selector field definition the narrowing check reads. */
export interface PersonSelectorDefinition {
    type: 'person';
    name: string;
    label?: string;
    selectable?: unknown;
    multiple?: unknown;
}


/** A stored person selector the edited Type narrows. */
export interface PersonSelectorNarrowing {
    name: string;
    label: string;
    becomesSingle: boolean;
    droppedKinds: PersonKind[];
}
