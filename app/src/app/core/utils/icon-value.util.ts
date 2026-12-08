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

export const ICON_FIELD_KIND = 'icon';

/** The server refuses a larger upload before converting it. */
export const ICON_MAX_UPLOAD_BYTES = 2 * 1024 * 1024;

/** The largest image the server converts, 4096 x 4096 pixels. */
export const ICON_MAX_PIXELS = 4096 * 4096;

/** Media types the server converts; SVG is refused. */
export const ICON_ACCEPTED_TYPES: ReadonlyArray<string> = Object.freeze([
    'image/png',
    'image/jpeg',
    'image/gif',
    'image/webp',
    'image/x-icon',
    'image/vnd.microsoft.icon'
]);

export const ICON_ACCEPT_ATTRIBUTE = ICON_ACCEPTED_TYPES.join(',');

/** Stands in for an image where a value is written as text, as the server's exports do. */
export const ICON_TEXT_PLACEHOLDER = '[icon]';

/** Non-standard names some systems report for accepted media types. */
const MEDIA_TYPE_ALIASES: Readonly<Record<string, string>> = {
    'image/jpg': 'image/jpeg',
    'image/pjpeg': 'image/jpeg',
    'image/x-png': 'image/png'
};

/** Some systems report no media type for these files, so the extension decides. */
const MEDIA_TYPE_BY_EXTENSION: Readonly<Record<string, string>> = {
    png: 'image/png',
    jpg: 'image/jpeg',
    jpeg: 'image/jpeg',
    gif: 'image/gif',
    webp: 'image/webp',
    ico: 'image/x-icon'
};

const IMAGE_DATA_URI = /^data:image\//i;
const SAFE_ICON_SOURCE = /^data:image\/(?:png|jpeg|gif|webp|x-icon|vnd\.microsoft\.icon);base64,[A-Za-z0-9+/]+={0,2}$/;
const DATA_URL_MEDIA_TYPE = /^data:[^;,]*/;


export function isIconField(field: unknown): boolean {
    return typeof field === 'object' && field !== null && (field as Record<string, unknown>)['type'] === ICON_FIELD_KIND;
}


/** Icon values are image data, so they cannot fill a text such as a summary line or an external link. */
export function withoutIconFields<T>(fields: ReadonlyArray<T> | null | undefined): T[] {
    return (fields ?? []).filter(field => !isIconField(field));
}


/** Whether a value is image data, which is never shown as text. */
export function isImageDataUri(value: unknown): boolean {
    return typeof value === 'string' && IMAGE_DATA_URI.test(value);
}


/** The value to show as text; image data becomes the icon placeholder. */
export function iconSafeText(value: unknown): unknown {
    return isImageDataUri(value) ? ICON_TEXT_PLACEHOLDER : value;
}


/** The value when it is a raster image data URI safe for an img src, otherwise null. */
export function toSafeIconSrc(value: unknown): string | null {
    return typeof value === 'string' && SAFE_ICON_SOURCE.test(value) ? value : null;
}


/** The media type an icon upload is sent as; null when the server would refuse the file kind. */
export function iconUploadMediaType(file: File): string | null {
    if (ICON_ACCEPTED_TYPES.includes(file.type)) {
        return file.type;
    }

    if (MEDIA_TYPE_ALIASES[file.type]) {
        return MEDIA_TYPE_ALIASES[file.type];
    }

    if (file.type) {
        return null;
    }

    const extension = file.name.split('.').pop()?.toLowerCase() ?? '';

    return MEDIA_TYPE_BY_EXTENSION[extension] ?? null;
}


/** Why a chosen file cannot be uploaded as an icon; null when it can. */
export function iconFileProblem(file: File): string | null {
    if (!iconUploadMediaType(file)) {
        return 'Choose a PNG, JPEG, GIF, WebP or ICO image. SVG is not accepted.';
    }

    if (file.size === 0) {
        return 'The file is empty. Choose another image.';
    }

    if (file.size > ICON_MAX_UPLOAD_BYTES) {
        return 'The image is larger than 2 MB. Choose a smaller file.';
    }

    return null;
}


/** The server reads the media type from the data URI, so a file read without one gets it set. */
export function withIconMediaType(dataUrl: string, mediaType: string): string {
    return dataUrl.replace(DATA_URL_MEDIA_TYPE, `data:${mediaType}`);
}


/** Why the browser cannot use a read image as an icon; null when it loads within the pixel limit. */
export function iconImageProblem(dataUrl: string): Promise<string | null> {
    return new Promise(resolve => {
        const image = new Image();

        image.onload = () => resolve(image.naturalWidth * image.naturalHeight > ICON_MAX_PIXELS
            ? `The image is ${image.naturalWidth} x ${image.naturalHeight} pixels. Choose one of at most 4096 x 4096.`
            : null);
        image.onerror = () => resolve('The file is not a readable image. Choose a PNG, JPEG, GIF, WebP or ICO image.');
        image.src = dataUrl;
    });
}
