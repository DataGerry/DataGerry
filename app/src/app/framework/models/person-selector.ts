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
import { SystemRef } from 'src/app/management/models/person-sync';

export type PersonKind = 'PERSON' | 'PERSON_GROUP';

export const PERSON_KINDS: ReadonlyArray<PersonKind> = ['PERSON', 'PERSON_GROUP'];

/** The icons of the default person Types. */
export const PERSON_KIND_ICONS: Readonly<Record<PersonKind, string>> = {
    PERSON: 'fas fa-user',
    PERSON_GROUP: 'fas fa-users'
};

export const PERSON_KIND_LABELS: Readonly<Record<PersonKind, string>> = {
    PERSON: 'Person',
    PERSON_GROUP: 'Person group'
};

/** One selectable or selected person / person group, as the backend renders it. */
export interface PersonSelection {
    object_id: number;
    type_id: number;
    type_label: string;
    kind: PersonKind;
    label: string | null;
    active: boolean;
    system_ref: SystemRef | null;
}

/** A selection as a picker offers it; ng-select neither adds nor removes a disabled one. */
export interface PersonFieldOption extends PersonSelection {
    display_label: string;
    disabled: boolean;
}

export interface PersonGroupsChange {
    add?: number[];
    remove?: number[];
}

export interface PersonGroupsAnswer {
    results: PersonSelection[];
    failed?: number[];
}

/** The groups route answers a bare list; a wrapped answer is read too. */
export type PersonGroupsBody = PersonSelection[] | PersonGroupsAnswer | null;

/** One row of a person's groups table. */
export interface PersonGroupRow {
    object_id: number;
    label: string;
    type_label: string;
    managed: boolean;
}

/** A person as a display shows it; only a selection the reader may see is linked. */
export interface PersonDisplayEntry {
    object_id: number;
    label: string;
    icon: string | null;
    kind_label: string | null;
    linked: boolean;
}

/** Stored value of a person field: one id (or null), or a list of ids when the field allows several. */
export type PersonFieldValue = number | number[] | null;

export interface PersonPickerQuery {
    kinds?: ReadonlyArray<PersonKind>;
    search?: string;
    ids?: ReadonlyArray<number>;
    page?: number;
    limit?: number;
}

export interface PersonPickerPage {
    results: PersonSelection[];
    total: number;
    page: number;
    limit: number;
}


/** Control error key of a selection the backend refused for holding a newly picked deactivated object. */
export const PERSON_INACTIVE_ERROR = 'personInactive';
