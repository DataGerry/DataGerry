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

import { ScopeValuesInputComponent } from './scope-values-input.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('ScopeValuesInputComponent', () => {

    let fixture: ComponentFixture<ScopeValuesInputComponent>;
    let changes: string[][];

    const field = (): HTMLInputElement => fixture.nativeElement.querySelector('.values-box__field');
    const chips = (): string[] => Array.from<HTMLElement>(fixture.nativeElement.querySelectorAll('.values-box__label'))
        .map(chip => chip.textContent.trim());

    function type(text: string): KeyboardEvent {
        field().value = text;
        const enter = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true });
        field().dispatchEvent(enter);
        fixture.detectChanges();

        return enter;
    }

    function paste(text: string): ClipboardEvent {
        const data = new DataTransfer();
        data.setData('text', text);
        const event = new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true });
        field().dispatchEvent(event);
        fixture.detectChanges();

        return event;
    }

    beforeEach(() => {
        TestBed.configureTestingModule({ imports: [ScopeValuesInputComponent] });
        fixture = TestBed.createComponent(ScopeValuesInputComponent);
        changes = [];
        fixture.componentInstance.registerOnChange(values => changes.push(values));
        fixture.detectChanges();
    });

    afterEach(() => fixture.destroy());

    it('adds a trimmed value on Enter without submitting the form', () => {
        const enter = type('  LT-1  ');

        expect(enter.defaultPrevented).toBeTrue();
        expect(chips()).toEqual(['LT-1']);
        expect(changes).toEqual([['LT-1']]);
        expect(field().value).toBe('');
    });


    it('ignores blanks and repeats', () => {
        type('LT-1');
        type('   ');
        type('LT-1');

        expect(chips()).toEqual(['LT-1']);
        expect(changes.length).toBe(1);
    });


    it('adds one value per line of a pasted list', () => {
        const event = paste('LT-1\r\nLT-2\n\nLT-3\n');

        expect(event.defaultPrevented).toBeTrue();
        expect(chips()).toEqual(['LT-1', 'LT-2', 'LT-3']);
    });


    it('lets a single-line paste land in the field', () => {
        const event = paste('LT-1');

        expect(event.defaultPrevented).toBeFalse();
        expect(chips()).toEqual([]);
    });


    it('stops at the limit', () => {
        fixture.componentRef.setInput('maxValues', 2);
        paste('a\nb\nc');

        expect(chips()).toEqual(['a', 'b']);
    });


    it('removes the last value on Backspace in an empty field', () => {
        fixture.componentInstance.writeValue(['a', 'b']);
        fixture.detectChanges();

        field().dispatchEvent(new KeyboardEvent('keydown', { key: 'Backspace', bubbles: true }));
        fixture.detectChanges();

        expect(chips()).toEqual(['a']);
        expect(changes).toEqual([['a']]);
    });


    it('removes a value with its chip button', () => {
        fixture.componentInstance.writeValue(['a', 'b']);
        fixture.detectChanges();

        const remove: HTMLButtonElement = fixture.nativeElement.querySelector('button[aria-label="Remove a"]');
        remove.click();
        fixture.detectChanges();

        expect(chips()).toEqual(['b']);
    });


    it('keeps a typed value when the field loses focus', () => {
        field().value = 'LT-9';
        field().dispatchEvent(new FocusEvent('blur'));
        fixture.detectChanges();

        expect(chips()).toEqual(['LT-9']);
    });


    it('disables the field and the chip buttons', () => {
        fixture.componentInstance.writeValue(['a']);
        fixture.componentInstance.setDisabledState(true);
        fixture.detectChanges();

        expect(field().disabled).toBeTrue();
        expect(fixture.nativeElement.querySelector('button[aria-label="Remove a"]').disabled).toBeTrue();
    });


    it('ties an error message to the field', () => {
        fixture.componentRef.setInput('errorMessage', 'Enter a number, e.g. 1500.');
        fixture.detectChanges();

        const error: HTMLElement = fixture.nativeElement.querySelector('.invalid-feedback');

        expect(error.textContent.trim()).toBe('Enter a number, e.g. 1500.');
        expect(field().getAttribute('aria-invalid')).toBe('true');
        expect(field().getAttribute('aria-describedby')).toBe(error.id);
    });
});
