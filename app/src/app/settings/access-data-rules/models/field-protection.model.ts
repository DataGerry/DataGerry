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

import { FieldAccess } from 'src/app/core/models/field-access.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Where a field is defined: on a Type, or on a global section template. */
export type FieldSource = 'type' | 'template';

export const FIELD_SOURCE_LABELS: Readonly<Record<FieldSource, string>> = {
    type: 'Type',
    template: 'Section template'
};

/** What the filtered user group may do with the field on one Type. */
export interface FieldGroupAccess {
    type_id: number;
    access: FieldAccess;
    required: boolean;
}

export interface FieldProtectionRow {
    source: FieldSource;
    source_id: number;
    source_name: string;
    name: string;
    label: string;
    kind: string;
    /** Field class name; null for a regular field. */
    protection: string | null;
    audit_relevant: boolean;
    required: boolean;
    regex: string | null;
    /** The Types carrying the field. */
    reach: number[];
    /** Only with the group filter. */
    group?: FieldGroupAccess[];
}

export interface FieldProtectionQuery {
    typeId?: number | null;
    groupId?: number | null;
}

/** Names the field by its source; carries only what changes. */
export interface FieldProtectionUpdate {
    source: FieldSource;
    source_id: number;
    name: string;
    protection?: string | null;
    audit_relevant?: boolean;
    required?: boolean;
    regex?: string | null;
}

export type PatternVerdict = 'match' | 'mismatch' | 'timed_out';

export interface PatternTestResult {
    value: string;
    verdict: PatternVerdict;
}

export const PATTERN_VERDICT_LABELS: Readonly<Record<PatternVerdict, string>> = {
    match: 'Matches',
    mismatch: 'Does not match',
    timed_out: 'Took too long'
};

/** The backend's limits for one pattern test. */
export const MAX_PATTERN_SAMPLES = 50;
export const MAX_PATTERN_SAMPLE_LENGTH = 1000;

export type FieldProtectionForm = FormGroup<{
    protection: FormControl<string | null>;
    audit_relevant: FormControl<boolean>;
    required: FormControl<boolean>;
    regex: FormControl<string>;
    comment: FormControl<string>;
}>;

/** A row of the Field Protection table. */
export interface FieldProtectionTableRow extends FieldProtectionRow {
    /** Unique per row: a field name repeats across sources. */
    key: string;
    classLabel: string;
}

export interface FieldClassOption {
    name: string;
    label: string;
}
