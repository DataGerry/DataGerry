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
/* ------------------------------------------------------------------------------------------------------------------ */

export const LINK_VALUE_MAX_LENGTH = 2048;

const WEB_SCHEMES: ReadonlySet<string> = new Set(['http', 'https']);
const SCHEME_PATTERN = /^([a-z][a-z0-9+.-]*):/i;
const CONTROL_CHARACTER_PATTERN = /\p{Cc}/u;
const WHITESPACE_PATTERN = /\s/;
const PLACEHOLDER_PATTERN = /\{[^{}]*\}/g;
const LEADING_PLACEHOLDER_PATTERN = /^\{[^{}]*\}/;
const PLACEHOLDER_SAMPLE = 'x';


/** Why a value is no http(s) web address, worded as the server words it; null when it is one. */
export function webLinkProblem(value: unknown, allowInnerSpaces = false): string | null {
    if (typeof value !== 'string') {
        return 'must be text';
    }

    if (CONTROL_CHARACTER_PATTERN.test(value)) {
        return 'must not contain a control character (a tab or a line break)';
    }

    if (value !== value.trim()) {
        return 'must not start or end with whitespace';
    }

    if (!allowInnerSpaces && WHITESPACE_PATTERN.test(value)) {
        return 'must not contain whitespace (write a space as %20)';
    }

    const scheme = SCHEME_PATTERN.exec(value)?.[1]?.toLowerCase();

    if (!scheme || !WEB_SCHEMES.has(scheme)) {
        return 'must start with http:// or https://';
    }

    if (!/^[a-z]+:\/\/[^/?#]/i.test(value)) {
        return 'must name a host after the scheme';
    }

    try {
        return new URL(value).hostname ? null : 'must name a host after the scheme';
    } catch {
        return 'is not a valid URL';
    }
}


/** Why a link field value would be refused; null for an empty value or a valid address. */
export function linkValueProblem(value: unknown): string | null {
    if (value === null || value === undefined || value === '') {
        return null;
    }

    if (typeof value === 'string' && value.length > LINK_VALUE_MAX_LENGTH) {
        return `is ${value.length} characters long, at most ${LINK_VALUE_MAX_LENGTH} are allowed`;
    }

    return webLinkProblem(value);
}


/** The value when it is an http(s) address safe to use as an href, otherwise null. */
export function toSafeWebUrl(value: unknown): string | null {
    return typeof value === 'string' && value && !webLinkProblem(value) ? value : null;
}


/** The address a scheme-less value most likely meant, e.g. `www.example.com`; null when there is none. */
export function suggestedWebUrl(value: unknown): string | null {
    if (typeof value !== 'string' || !value || SCHEME_PATTERN.test(value)) {
        return null;
    }

    const candidate = `https://${value}`;

    return webLinkProblem(candidate) ? null : candidate;
}


/** Why an external link href can never become a web address; an href starting with a placeholder passes. */
export function externalHrefProblem(href: unknown): string | null {
    if (typeof href !== 'string') {
        return 'must be text';
    }

    if (LEADING_PLACEHOLDER_PATTERN.test(href)) {
        return null;
    }

    return webLinkProblem(href.replace(PLACEHOLDER_PATTERN, PLACEHOLDER_SAMPLE), true);
}
