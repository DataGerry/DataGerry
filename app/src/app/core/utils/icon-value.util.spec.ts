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
    ICON_MAX_UPLOAD_BYTES,
    iconFileProblem,
    iconSafeText,
    isImageDataUri,
    iconUploadMediaType,
    isIconField,
    toSafeIconSrc,
    withIconMediaType,
    withoutIconFields
} from './icon-value.util';

const PNG_SOURCE = 'data:image/png;base64,iVBORw0KGgo=';

const fileOf = (name: string, type: string, size = 10) => new File([new Uint8Array(size)], name, { type });

describe('toSafeIconSrc', () => {

    it('accepts raster image data URIs', () => {
        expect(toSafeIconSrc(PNG_SOURCE)).toBe(PNG_SOURCE);
        expect(toSafeIconSrc('data:image/jpeg;base64,/9j/4AAQ')).toBe('data:image/jpeg;base64,/9j/4AAQ');
    });

    it('refuses SVG, other schemes and anything that is no data URI', () => {
        expect(toSafeIconSrc('data:image/svg+xml;base64,PHN2Zz4=')).toBeNull();
        expect(toSafeIconSrc('https://example.com/logo.png')).toBeNull();
        expect(toSafeIconSrc('javascript:alert(1)')).toBeNull();
        expect(toSafeIconSrc(`${PNG_SOURCE}"onerror="x`)).toBeNull();
        expect(toSafeIconSrc(null)).toBeNull();
        expect(toSafeIconSrc(42)).toBeNull();
    });
});

describe('icon uploads', () => {

    it('accepts PNG, JPEG, GIF, WebP and ICO files', () => {
        for (const type of ['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/x-icon']) {
            expect(iconFileProblem(fileOf('icon', type))).toBeNull();
        }
    });

    it('refuses SVG and files that are no image', () => {
        expect(iconFileProblem(fileOf('logo.svg', 'image/svg+xml'))).toContain('SVG is not accepted');
        expect(iconFileProblem(fileOf('notes.txt', 'text/plain'))).toContain('SVG is not accepted');
    });

    it('refuses a file over 2 MB before reading it', () => {
        expect(iconFileProblem(fileOf('big.png', 'image/png', ICON_MAX_UPLOAD_BYTES + 1))).toContain('larger than 2 MB');
        expect(iconFileProblem(fileOf('max.png', 'image/png', ICON_MAX_UPLOAD_BYTES))).toBeNull();
    });

    it('accepts non-standard names of accepted media types and refuses an empty file', () => {
        expect(iconUploadMediaType(fileOf('photo.jpg', 'image/jpg'))).toBe('image/jpeg');
        expect(iconUploadMediaType(fileOf('old.png', 'image/x-png'))).toBe('image/png');
        expect(iconFileProblem(fileOf('empty.png', 'image/png', 0))).toContain('empty');
    });

    it('takes the media type from the extension when the system reports none', () => {
        expect(iconUploadMediaType(fileOf('favicon.ICO', ''))).toBe('image/x-icon');
        expect(iconUploadMediaType(fileOf('logo.svg', ''))).toBeNull();
        expect(withIconMediaType('data:application/octet-stream;base64,AAAB', 'image/x-icon'))
            .toBe('data:image/x-icon;base64,AAAB');
    });
});

describe('icon values as text', () => {

    it('replaces any image data by the placeholder and keeps other values', () => {
        expect(iconSafeText('data:image/svg+xml;base64,PHN2Zz4=')).toBe('[icon]');
        expect(iconSafeText(PNG_SOURCE)).toBe('[icon]');
        expect(iconSafeText('srv-01')).toBe('srv-01');
        expect(iconSafeText(42)).toBe(42);
        expect(isImageDataUri('DATA:IMAGE/PNG;base64,AA')).toBeTrue();
    });
});

describe('icon fields', () => {

    it('leaves icon fields out', () => {
        const fields = [{ name: 'logo', type: 'icon' }, { name: 'docs', type: 'link' }];

        expect(isIconField(fields[0])).toBeTrue();
        expect(withoutIconFields(fields)).toEqual([{ name: 'docs', type: 'link' }]);
        expect(withoutIconFields(null)).toEqual([]);
    });
});
