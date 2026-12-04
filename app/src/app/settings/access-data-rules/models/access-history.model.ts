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
import { FormControl, FormGroup } from '@angular/forms';

import { CollectionParameters } from 'src/app/services/models/api-parameter';
/* ------------------------------------------------------------------------------------------------------------------ */

export type AccessHistoryKind =
    | 'field_class'
    | 'scope_role'
    | 'assignment'
    | 'field_rule'
    | 'field_protection'
    | 'history_settings';

export const ACCESS_HISTORY_KIND_LABELS: Readonly<Record<AccessHistoryKind, string>> = {
    field_class: 'Field class',
    scope_role: 'Scope role',
    assignment: 'Assignment',
    field_rule: 'Field Rule',
    field_protection: 'Field protection',
    history_settings: 'History settings'
};

export type AccessHistoryAction = 'create' | 'update' | 'delete';

export const ACCESS_HISTORY_ACTION_LABELS: Readonly<Record<AccessHistoryAction, string>> = {
    create: 'Created',
    update: 'Changed',
    delete: 'Deleted'
};

/** What made the change: an access route, or a cascade of another write. */
export type AccessHistorySource =
    | 'route'
    | 'group_delete'
    | 'type_delete'
    | 'configuration_reset'
    | 'scope_role_delete'
    | 'field_class_delete'
    | 'rule_wizard';

export const ACCESS_HISTORY_SOURCE_LABELS: Readonly<Record<AccessHistorySource, string>> = {
    route: 'Direct change',
    group_delete: 'User group deleted',
    type_delete: 'Type deleted',
    configuration_reset: 'Configuration reset',
    scope_role_delete: 'Scope role deleted',
    field_class_delete: 'Field class deleted',
    rule_wizard: 'Rule wizard'
};

export interface AccessHistoryEntry {
    public_id: number;
    time: { $date: number };
    user_id: number;
    user_name: string;
    action: AccessHistoryAction;
    kind: AccessHistoryKind;
    /** `<source>:<source id>:<field>` for field protection. */
    document_id: number | string;
    before: Record<string, unknown> | null;
    after: Record<string, unknown> | null;
    changed: string[];
    comment: string | null;
    /** The user groups it concerns, fixed when it was written. */
    group_ids: number[];
    source: AccessHistorySource;
}

export interface AccessHistoryFilter {
    groupId?: number | null;
    kind?: AccessHistoryKind | null;
    documentId?: string | null;
    search?: string;
}

export type AccessHistoryListParams = Partial<CollectionParameters> & AccessHistoryFilter;

export type AccessHistoryExportFormat = 'json' | 'csv';

/** `0` keeps every entry. */
export interface AccessHistorySettings {
    retention_days: number;
}

/** The backend stores the retention in seconds, which caps it at about 68 years. */
export const MAX_RETENTION_DAYS = 24855;

/** One changed key of an entry, as the diff view shows it. */
export interface AccessHistoryDiffRow {
    key: string;
    before: string;
    after: string;
}

export interface AccessHistoryKindOption {
    value: AccessHistoryKind;
    label: string;
}

export const ACCESS_HISTORY_KIND_OPTIONS: readonly AccessHistoryKindOption[] = (
    Object.keys(ACCESS_HISTORY_KIND_LABELS) as AccessHistoryKind[]
).map(value => ({ value, label: ACCESS_HISTORY_KIND_LABELS[value] }));

export interface AccessHistoryGroupOption {
    public_id: number;
    label: string;
}

/** Shown for a missing or null value. */
export const EMPTY_HISTORY_VALUE = 'empty';

export type AccessHistorySettingsForm = FormGroup<{
    keepAll: FormControl<boolean>;
    /** Digits as typed; read only while not keeping every entry. */
    retention_days: FormControl<string>;
    comment: FormControl<string>;
}>;
