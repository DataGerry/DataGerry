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
import { UntypedFormControl } from '@angular/forms';

import {
    LINK_VALUE_MAX_LENGTH,
    externalHrefProblem,
    linkValueProblem,
    suggestedWebUrl,
    toSafeWebUrl,
    webLinkProblem
} from './web-link.util';
import { externalHrefValidator, webLinkValidator } from './web-link-validator';

describe('webLinkProblem', () => {

    it('accepts http and https addresses as sent, whatever their letter case', () => {
        expect(webLinkProblem('https://wiki.example.com/page')).toBeNull();
        expect(webLinkProblem('HTTP://EXAMPLE.COM/a%20b')).toBeNull();
    });

    it('refuses other schemes and scheme-less addresses', () => {
        const scheme = 'must start with http:// or https://';

        expect(webLinkProblem('www.example.com')).toBe(scheme);
        expect(webLinkProblem('javascript:alert(1)')).toBe(scheme);
        expect(webLinkProblem('data:text/html,x')).toBe(scheme);
        expect(webLinkProblem('mailto:a@b.de')).toBe(scheme);
        expect(webLinkProblem('ftp://example.com')).toBe(scheme);
        expect(webLinkProblem('file:///etc/passwd')).toBe(scheme);
    });

    it('refuses an address without a host', () => {
        expect(webLinkProblem('https://')).toBe('must name a host after the scheme');
    });

    it('refuses whitespace, padding and control characters', () => {
        expect(webLinkProblem('https://example.com/a b')).toBe('must not contain whitespace (write a space as %20)');
        expect(webLinkProblem(' https://example.com')).toBe('must not start or end with whitespace');
        expect(webLinkProblem('https://example.com/\tx')).toBe('must not contain a control character (a tab or a line break)');
    });

    it('refuses a malformed address and a value that is no text', () => {
        expect(webLinkProblem('https://[::1')).toBe('is not a valid URL');
        expect(webLinkProblem(42)).toBe('must be text');
    });
});

describe('linkValueProblem', () => {

    it('leaves an empty value to the required check', () => {
        expect(linkValueProblem(null)).toBeNull();
        expect(linkValueProblem('')).toBeNull();
    });

    it('refuses an address over the length cap', () => {
        const value = `https://example.com/${'a'.repeat(LINK_VALUE_MAX_LENGTH)}`;

        expect(linkValueProblem(value)).toBe(`is ${value.length} characters long, at most 2048 are allowed`);
    });
});

describe('toSafeWebUrl', () => {

    it('returns only http and https addresses', () => {
        expect(toSafeWebUrl('https://example.com')).toBe('https://example.com');
        expect(toSafeWebUrl('javascript:alert(1)')).toBeNull();
        expect(toSafeWebUrl('mailto:a@b.de')).toBeNull();
        expect(toSafeWebUrl(null)).toBeNull();
    });
});

describe('suggestedWebUrl', () => {

    it('offers https for a scheme-less address only', () => {
        expect(suggestedWebUrl('www.example.com')).toBe('https://www.example.com');
        expect(suggestedWebUrl('https://example.com')).toBeNull();
        expect(suggestedWebUrl('javascript:alert(1)')).toBeNull();
        expect(suggestedWebUrl('not an address')).toBeNull();
    });
});

describe('externalHrefProblem', () => {

    it('accepts placeholders as plain words', () => {
        expect(externalHrefProblem('https://tickets.example.com/{}')).toBeNull();
        expect(externalHrefProblem('https://{}.example.com/')).toBeNull();
        expect(externalHrefProblem('https://tickets.example.com/?q={} {}')).toBeNull();
    });

    it('accepts an href that starts with a placeholder', () => {
        expect(externalHrefProblem('{}')).toBeNull();
    });

    it('refuses an href that can never be a web address', () => {
        const scheme = 'must start with http:// or https://';

        expect(externalHrefProblem('javascript:alert({})')).toBe(scheme);
        expect(externalHrefProblem('mailto:{}@example.com')).toBe(scheme);
        expect(externalHrefProblem('ssh://{}')).toBe(scheme);
        expect(externalHrefProblem('tickets.example.com/{}')).toBe(scheme);
        expect(externalHrefProblem('http{}://example.com')).toBe(scheme);
        expect(externalHrefProblem(' https://example.com/{}')).toBe('must not start or end with whitespace');
    });
});

describe('web link validators', () => {

    it('report the reason a link value or external href is refused', () => {
        expect(webLinkValidator(new UntypedFormControl('www.example.com')))
            .toEqual({ webLink: 'must start with http:// or https://' });
        expect(webLinkValidator(new UntypedFormControl(''))).toBeNull();
        expect(externalHrefValidator(new UntypedFormControl('mailto:{}')))
            .toEqual({ externalHref: 'must start with http:// or https://' });
        expect(externalHrefValidator(new UntypedFormControl(''))).toBeNull();
    });
});
