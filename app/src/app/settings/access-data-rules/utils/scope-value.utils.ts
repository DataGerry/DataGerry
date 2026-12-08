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
import {
    ME_TOKEN,
    SCOPE_DATETIME_KIND,
    SCOPE_PERSON_KIND,
    SCOPE_USER_KIND,
    SCOPE_VALUE_MESSAGES,
    ScopeCatalogue
} from '../models/scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const DATE_KIND = 'date';
const CHECKBOX_KIND = 'checkbox';
const OPTION_KINDS = new Set(['select', 'radio']);
const NUMBER_KIND = 'number';
const REF_KIND = 'ref';
const NUL_CHARACTER = '\u0000';
/** A BSON int64, the widest whole number the server stores. */
const MAX_SCOPE_INTEGER = 2n ** 63n - 1n;
const DIGIT_PART = String.raw`\d(?:_?\d)*`;
/** What Python's float() reads, ASCII digits only; nan and inf are refused anyway. */
const NUMBER_TEXT = new RegExp(
    String.raw`^[+-]?(?:(?:${DIGIT_PART})?\.${DIGIT_PART}|${DIGIT_PART}\.?)(?:[eE][+-]?${DIGIT_PART})?$`
);
const WHOLE_TEXT = /^[+-]?\d+$/;
const ID_TEXT = /^\d+$/;

/** A Type's date field, or a time key of the object; both compare by day. */
export function isDateKind(kind: string | undefined): boolean {
    return kind === DATE_KIND || kind === SCOPE_DATETIME_KIND;
}


export function isCheckboxKind(kind: string | undefined): boolean {
    return kind === CHECKBOX_KIND;
}


export function isOptionKind(kind: string | undefined): boolean {
    return !!kind && OPTION_KINDS.has(kind);
}


export function isUserKind(kind: string | undefined): boolean {
    return kind === SCOPE_USER_KIND;
}


export function isPersonKind(kind: string, catalogue: ScopeCatalogue): boolean {
    return kind === SCOPE_PERSON_KIND || kind === catalogue.multiple_person_kind;
}


/** Why the server would refuse a typed value of the field kind; '' when it takes it. */
export function scopeValueProblem(input: string | null, kind: string | undefined, catalogue: ScopeCatalogue): string {
    // A cleared select leaves null.
    const raw = input ?? '';

    if (raw.includes(NUL_CHARACTER)) {
        return SCOPE_VALUE_MESSAGES.nul;
    }

    const value = raw.trim();

    if (!value) {
        return '';
    }

    if (kind === NUMBER_KIND) {
        return numberProblem(value);
    }

    if (isUserKind(kind)) {
        return ID_TEXT.test(value) ? idProblem(value) : SCOPE_VALUE_MESSAGES.notAUserId;
    }

    return isIdKind(kind, catalogue) && ID_TEXT.test(value) && exceedsScopeInteger(BigInt(value))
        ? SCOPE_VALUE_MESSAGES.tooLarge
        : '';
}


/** The first refused value of a list, named unless it holds a NUL; '' when none. */
export function scopeListProblem(values: string[], kind: string | undefined, catalogue: ScopeCatalogue): string {
    for (const value of values) {
        const problem = scopeValueProblem(value, kind, catalogue);

        if (problem) {
            return problem === SCOPE_VALUE_MESSAGES.nul ? problem : `"${value.trim()}": ${problem}`;
        }
    }

    return '';
}


/** Why the server would refuse the object id or CIDR of a block row; '' when it takes it. */
export function scopeTargetProblem(input: string | null): string {
    // A cleared select leaves null.
    const raw = input ?? '';

    if (raw.includes(NUL_CHARACTER)) {
        return SCOPE_VALUE_MESSAGES.nul;
    }

    const value = raw.trim();

    if (!ID_TEXT.test(value)) {
        return '';
    }

    return idProblem(value);
}


/** Ids beyond 2^53 would lose digits as a JSON number. */
export function toId(value: string): number | null {
    return ID_TEXT.test(value) && Number(value) >= 1 && Number.isSafeInteger(Number(value)) ? Number(value) : null;
}


export function isMeToken(value: unknown): boolean {
    return isRecord(value) && value['user'] === ME_TOKEN;
}


export function containsNul(value: string): boolean {
    return value.includes(NUL_CHARACTER);
}


export function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

/** Kinds whose values are object ids. */
function isIdKind(kind: string | undefined, catalogue: ScopeCatalogue): boolean {
    return kind === REF_KIND || (!!kind && isPersonKind(kind, catalogue));
}


/** Mirrors the server's cast: a whole text is read exactly, any other text as a float, whole unless it has a dot. */
function numberProblem(value: string): string {
    if (!NUMBER_TEXT.test(value)) {
        return SCOPE_VALUE_MESSAGES.notANumber;
    }

    if (WHOLE_TEXT.test(value)) {
        return exceedsScopeInteger(BigInt(value)) ? SCOPE_VALUE_MESSAGES.tooLarge : '';
    }

    const number = Number(value.replaceAll('_', ''));

    if (!Number.isFinite(number)) {
        return SCOPE_VALUE_MESSAGES.tooLarge;
    }

    return Number.isInteger(number) && !value.includes('.') && exceedsScopeInteger(BigInt(number))
        ? SCOPE_VALUE_MESSAGES.tooLarge
        : '';
}


/** An id is sent as a JSON number, which keeps no more digits than a safe integer. */
function idProblem(value: string): string {
    if (exceedsScopeInteger(BigInt(value))) {
        return SCOPE_VALUE_MESSAGES.tooLarge;
    }

    return Number.isSafeInteger(Number(value)) ? '' : SCOPE_VALUE_MESSAGES.idTooLarge;
}


function exceedsScopeInteger(value: bigint): boolean {
    return value > MAX_SCOPE_INTEGER || value < -MAX_SCOPE_INTEGER;
}
