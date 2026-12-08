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
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { IconUploadComponent } from './icon-upload.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const PNG_BYTES = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='),
    character => character.charCodeAt(0));

describe('IconUploadComponent (app-icon-upload)', () => {
    let fixture: ComponentFixture<IconUploadComponent>;
    let component: IconUploadComponent;
    let changes: Array<string | null>;
    let touched: number;

    const query = <T extends HTMLElement>(selector: string): T => fixture.nativeElement.querySelector(selector);

    const pickerWith = (file: File | null) =>
        ({ files: { item: () => file }, value: 'C:\\fakepath\\icon' }) as unknown as HTMLInputElement;

    beforeEach(async () => {
        await TestBed.configureTestingModule({ imports: [IconUploadComponent] }).compileComponents();

        fixture = TestBed.createComponent(IconUploadComponent);
        component = fixture.componentInstance;
        fixture.componentRef.setInput('label', 'Logo');
        changes = [];
        touched = 0;
        component.registerOnChange(value => changes.push(value));
        component.registerOnTouched(() => touched++);
        fixture.detectChanges();
    });

    it('sends a picked image as a data URI and clears the native input', async () => {
        const picker = pickerWith(new File([PNG_BYTES], 'logo.png', { type: 'image/png' }));

        await component.onFilePicked(picker);
        fixture.detectChanges();

        expect(changes.length).toBe(1);
        expect(changes[0]).toMatch(/^data:image\/png;base64,iVBORw0KGgo/);
        expect(picker.value).toBe('');
        expect(touched).toBe(1);
        expect(query('.icon-upload__preview img')).not.toBeNull();
    });

    it('sets the media type of a file the system reports without one', async () => {
        await component.onFilePicked(pickerWith(new File([PNG_BYTES], 'favicon.ico', { type: '' })));

        expect(changes[0]).toMatch(/^data:image\/x-icon;base64,/);
    });

    it('refuses an SVG without reading it and announces why', async () => {
        await component.onFilePicked(pickerWith(new File(['<svg/>'], 'logo.svg', { type: 'image/svg+xml' })));
        fixture.detectChanges();

        const error = query('.icon-upload__error');

        expect(changes).toEqual([]);
        expect(error.getAttribute('role')).toBe('alert');
        expect(query('input[type=file]').getAttribute('aria-describedby')).toContain(error.id);
        expect(query('button').getAttribute('aria-describedby')).toContain(error.id);
    });

    it('announces outer messages through the upload button', () => {
        fixture.componentRef.setInput('describedBy', 'logo-field-error');
        fixture.detectChanges();

        expect(query('button').getAttribute('aria-describedby')).toBe(`${component.inputId()}-hint logo-field-error`);
    });

    it('lets a refusal cancel a read that is still running', async () => {
        const reading = component.onFilePicked(pickerWith(new File([PNG_BYTES], 'logo.png', { type: 'image/png' })));

        await component.onFilePicked(pickerWith(new File(['<svg/>'], 'logo.svg', { type: 'image/svg+xml' })));
        await reading;

        expect(changes).toEqual([]);
        expect(component.error()).toContain('SVG is not accepted');
    });

    it('refuses a renamed file the browser cannot load as an image, keeping the value', async () => {
        component.writeValue('data:image/png;base64,iVBORw0KGgo=');

        await component.onFilePicked(pickerWith(new File(['just some text'], 'notes.png', { type: 'image/png' })));
        fixture.detectChanges();

        expect(changes).toEqual([]);
        expect(component.value()).toBe('data:image/png;base64,iVBORw0KGgo=');
        expect(query('.icon-upload__error').textContent).toContain('not a readable image');
    });

    it('refuses a file over 2 MB', async () => {
        await component.onFilePicked(pickerWith(new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'big.png', { type: 'image/png' })));

        expect(changes).toEqual([]);
        expect(component.error()).toContain('larger than 2 MB');
    });

    it('shows a stored icon and keeps it untouched until the user acts', () => {
        const stored = 'data:image/png;base64,iVBORw0KGgo=';

        component.writeValue(stored);
        fixture.detectChanges();

        expect(component.value()).toBe(stored);
        expect(changes).toEqual([]);
        expect(query('.icon-upload__preview img').getAttribute('src')).toBe(stored);
    });

    it('empties the value on remove and moves focus to the upload button', () => {
        component.writeValue('data:image/png;base64,iVBORw0KGgo=');
        fixture.detectChanges();
        document.body.appendChild(fixture.nativeElement);

        component.remove();
        fixture.detectChanges();

        expect(changes).toEqual([null]);
        expect(document.activeElement?.getAttribute('aria-label')).toBe('Upload icon: Logo');
        fixture.nativeElement.remove();
    });

    it('drops a read that finishes after the value was replaced', async () => {
        const reading = component.onFilePicked(pickerWith(new File([PNG_BYTES], 'logo.png', { type: 'image/png' })));

        component.writeValue(null);
        await reading;

        expect(changes).toEqual([]);
        expect(component.value()).toBeNull();
        expect(component.reading()).toBeFalse();
    });

    it('disables the picker and its buttons with the form', () => {
        component.writeValue('data:image/png;base64,iVBORw0KGgo=');
        component.setDisabledState(true);
        fixture.detectChanges();

        const buttons = Array.from(fixture.nativeElement.querySelectorAll('button')) as HTMLButtonElement[];

        expect(query<HTMLInputElement>('input[type=file]').disabled).toBeTrue();
        expect(buttons.length).toBe(2);
        expect(buttons.every(button => button.disabled)).toBeTrue();
    });
});
