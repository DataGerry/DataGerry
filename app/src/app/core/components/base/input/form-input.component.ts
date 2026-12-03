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

* You should have received a copy of the GNU Affero General Public License
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Component, Input, forwardRef, ChangeDetectionStrategy } from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';

@Component({
    selector: 'app-form-input',
    templateUrl: './form-input.component.html',
    styleUrls: ['./form-input.component.scss'],
    providers: [
        {
            provide: NG_VALUE_ACCESSOR,
            useExisting: forwardRef(() => FormInputComponent),
            multi: true
        }
    ],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class FormInputComponent implements ControlValueAccessor {
  /** Ties the label to the input; unique per instance. */
  public readonly controlId = `form-input-${ ++FormInputComponent.instances }`;

  private static instances = 0;

  @Input() label: string;
  /** Names the input when there is no visible label. */
  @Input() ariaLabel: string = '';
  @Input() placeholder: string = '';
  @Input() required: boolean = false;
  @Input() type: string = 'text';
  @Input() disabled: boolean = false;
  @Input() errorMessage: string = '';
  /** Short guidance shown under the control. */
  @Input() hint: string = '';
  @Input() readonly: boolean = false;
  /** Strips every non-digit character, typed or pasted. */
  @Input() digitsOnly: boolean = false;

  /** Ids of the hint and error, or null when neither is shown. */
  get describedBy(): string | null {
    const ids = [
      this.hint ? `${ this.controlId }-hint` : '',
      this.errorMessage ? `${ this.controlId }-error` : ''
    ].filter(Boolean);

    return ids.length ? ids.join(' ') : null;
  }

  private innerValue: any = '';

  // ControlValueAccessor interface
  onChange: any = () => {};
  onTouched: any = () => {};

  set value(val: any) {
    if (val !== this.innerValue) {
      this.innerValue = val;
      this.onChange(val);
    }
  }

  get value(): any {
    return this.innerValue;
  }

  writeValue(value: any): void {
    this.innerValue = value;
  }

  registerOnChange(fn: any): void {
    this.onChange = fn;
  }

  registerOnTouched(fn: any): void {
    this.onTouched = fn;
  }

  setDisabledState?(isDisabled: boolean): void {
    this.disabled = isDisabled;
  }

  // Template event handlers
  public onInput(event: Event): void {
    const target = event.target as HTMLInputElement;

    if (this.digitsOnly) {
      target.value = target.value.replace(/\D/g, '');
    }

    this.value = target.value;
  }

  public onBlur(): void {
    this.onTouched();
  }
}
