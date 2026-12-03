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
import { ChangeDetectionStrategy, Component, ElementRef, forwardRef, input, signal, viewChild } from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';

import { ButtonSize, ButtonVariant } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Free-text values as chips; Enter adds one, a pasted list adds one per line. */
@Component({
    selector: 'app-scope-values-input',
    imports: [CoreModule],
    templateUrl: './scope-values-input.component.html',
    styleUrls: ['./scope-values-input.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush,
    providers: [
        { provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => ScopeValuesInputComponent), multi: true }
    ]
})
export class ScopeValuesInputComponent implements ControlValueAccessor {
    public readonly ariaLabel = input('Values');
    public readonly placeholder = input('Type, press Enter');
    public readonly maxValues = input(Number.POSITIVE_INFINITY);
    public readonly errorMessage = input('');
    /** Touch screens get the 44px button size; a link button keeps a 24px height, so they get the ghost one. */
    private readonly isTouch = isTouchScreen();
    public readonly removeButtonSize: ButtonSize = this.isTouch ? 'lg' : 'xs';
    public readonly removeButtonVariant: ButtonVariant = this.isTouch ? 'ghost' : 'link';

    /** Ties the error to the field; unique per instance. */
    public readonly errorId = `scope-values-error-${++ScopeValuesInputComponent.instances}`;

    public readonly values = signal<string[]>([]);
    public readonly isDisabled = signal(false);

    private static instances = 0;

    private readonly field = viewChild.required<ElementRef<HTMLInputElement>>('field');
    private onChange: (values: string[]) => void = () => undefined;
    private onTouched: () => void = () => undefined;

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    /** Keeps Enter from submitting the surrounding form. */
    public onEnter(event: Event): void {
        event.preventDefault();
        this.commitDraft();
    }


    public onBackspace(): void {
        if (!this.field().nativeElement.value && this.values().length) {
            this.onRemove(this.values().length - 1);
        }
    }


    public onPaste(event: ClipboardEvent): void {
        const text = event.clipboardData?.getData('text') ?? '';

        if (!/[\r\n]/.test(text)) {
            return;
        }

        event.preventDefault();
        this.addValues(text.split(/\r?\n/));
    }


    public onBlur(): void {
        this.commitDraft();
        this.onTouched();
    }


    public onRemove(index: number): void {
        this.values.update(values => values.filter((_, position) => position !== index));
        this.onChange(this.values());
        this.field().nativeElement.focus();
    }


    /** Focuses the field on a click beside the chips. */
    public onBoxMouseDown(event: MouseEvent): void {
        if (event.target === event.currentTarget) {
            event.preventDefault();
            this.field().nativeElement.focus();
        }
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public writeValue(values: string[] | null): void {
        this.values.set(Array.isArray(values) ? values : []);
    }


    public registerOnChange(onChange: (values: string[]) => void): void {
        this.onChange = onChange;
    }


    public registerOnTouched(onTouched: () => void): void {
        this.onTouched = onTouched;
    }


    public setDisabledState(isDisabled: boolean): void {
        this.isDisabled.set(isDisabled);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private commitDraft(): void {
        const field = this.field().nativeElement;

        if (field.value.trim()) {
            this.addValues([field.value]);
        }

        field.value = '';
    }


    /** Trimmed, without blanks or repeats, and only up to the limit. */
    private addValues(candidates: string[]): void {
        const values = [...this.values()];

        for (const candidate of candidates) {
            const value = candidate.trim();

            if (value && !values.includes(value) && values.length < this.maxValues()) {
                values.push(value);
            }
        }

        if (values.length !== this.values().length) {
            this.values.set(values);
            this.onChange(values);
        }
    }
}
