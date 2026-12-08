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
/* ------------------------------------------------------------------------------------------------------------------ */

export interface UserTokenValue {
    user: string;
}

/** Keyed by the catalogue's relative_date_key, e.g. {days_ago: 30}. */
export type RelativeDateValue = Record<string, number>;

export type ScopeScalar = string | number | boolean | RelativeDateValue;

export type ScopeConditionValue = ScopeScalar | ScopeScalar[] | UserTokenValue;

export interface FieldCondition {
    field: string;
    op: string;
    value?: ScopeConditionValue;
}

export interface WithinCondition {
    within: number;
}

/** An object id or a CIDR. */
export interface InNetworkCondition {
    in_network: number | string;
}

export interface RelatedToCondition {
    related_to: number;
    relation?: number;
}

export type ScopeCondition = FieldCondition | WithinCondition | InNetworkCondition | RelatedToCondition;

/** The condition rows the builder can edit; block rows only when the catalogue lists the block. */
export type ScopeRowKind = 'field' | 'within' | 'in_network' | 'related_to';

export const SCOPE_BLOCK_KINDS: readonly Exclude<ScopeRowKind, 'field'>[] = ['within', 'in_network', 'related_to'];

/** The person selector marker a user token needs on the field. */
export const USER_TOKEN_MARKERS: Readonly<Record<string, string>> = {
    person: 'PERSON',
    groups: 'PERSON_GROUP'
};

export const USER_TOKEN_LABELS: Readonly<Record<string, string>> = {
    person: 'The member\'s own person',
    groups: 'The member\'s person groups'
};

export const SCOPE_OPERATOR_LABELS: Readonly<Record<string, string>> = {
    equals: 'is',
    not_equals: 'is not',
    in: 'is one of',
    not_in: 'is none of',
    contains: 'contains',
    starts_with: 'starts with',
    lt: 'is less than',
    lte: 'is at most',
    gt: 'is greater than',
    gte: 'is at least',
    between: 'is between',
    exists: 'is set',
    is_empty: 'is empty'
};

export const SCOPE_ROW_KIND_LABELS: Readonly<Record<ScopeRowKind, string>> = {
    field: 'Field value',
    within: 'Within a location',
    in_network: 'In a network',
    related_to: 'Related to an object'
};

/** What the server refuses in a typed value. */
export const SCOPE_VALUE_MESSAGES = {
    nul: 'Remove the hidden NUL character from this value.',
    notANumber: 'Enter a number, e.g. 1500.',
    tooLarge: 'This number is too large to store.',
    idTooLarge: 'This ID is too large to exist.'
} as const;

/** Lists relations to narrow a related_to condition. */
export const RELATION_VIEW_RIGHT = 'base.framework.relation.view';

/** Tells field options apart from block kinds in the condition dropdown. */
export const SCOPE_FIELD_OPTION_PREFIX = 'field:';

export interface ScopeCatalogueLimits {
    conditions: number;
    list_values: number;
    text_length: number;
    days_ago: number;
}

/** What the scope builder may offer, as GET /access/scope_catalogue answers it. */
export interface ScopeCatalogue {
    operators: string[];
    kind_operators: Record<string, string[]>;
    multiple_person_kind: string;
    no_value_operators: string[];
    list_operators: string[];
    pair_operators: string[];
    blocks: string[];
    related_to_filter: string;
    tokens: string[];
    token_operators: string[];
    relative_date_key: string;
    limits: ScopeCatalogueLimits;
}

/** A field of the role's Types that a condition may compare. */
export interface ScopeFieldOption {
    name: string;
    label: string;
    kind: string;
    /** Option names of a select / radio field. */
    options: string[];
    /** Person selector markers (PERSON / PERSON_GROUP). */
    selectable: string[];
}

export type ScopeValueShape = 'none' | 'single' | 'list' | 'pair';

/** How a field row's value is entered. */
export type ScopeValueMode = 'value' | 'token' | 'days_ago';

export interface ScopeOption {
    value: string;
    label: string;
}

/** A condition dropdown option: a field or a block kind. */
export interface ScopeConditionOption extends ScopeOption {
    group: string;
}

/** A row's option list, kept while the values it was built from stay the same. */
export interface ScopeOptionCacheEntry {
    deps: readonly unknown[];
    items: ScopeOption[];
}

export type ScopeRowForm = FormGroup<{
    kind: FormControl<ScopeRowKind>;
    field: FormControl<string | null>;
    op: FormControl<string | null>;
    valueMode: FormControl<ScopeValueMode>;
    value: FormControl<string>;
    upper: FormControl<string>;
    /** The values of a list operator: chosen options, or typed values on free-text kinds. */
    listOptions: FormControl<string[]>;
    token: FormControl<string | null>;
    /** The object id, location id or CIDR of a block row. */
    target: FormControl<string>;
    relation: FormControl<string>;
}>;

export type ScopeRowValue = ReturnType<ScopeRowForm['getRawValue']>;

/** The Type data the builder reads its fields from. */
export interface ScopeTypeFields {
    public_id: number;
    label: string;
    fields: unknown[];
    render_meta?: { sections?: unknown[] };
}
