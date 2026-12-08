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
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    ElementRef,
    computed,
    forwardRef,
    inject,
    input,
    signal,
    viewChild
} from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';

import { CoreModule } from '../../../core.module';
import { IconValueComponent } from '../../field-values/icon-value/icon-value.component';
import { readFileAsDataUrl } from '../../../utils/file-read.util';
import {
    ICON_ACCEPT_ATTRIBUTE,
    iconFileProblem,
    iconImageProblem,
    iconUploadMediaType,
    toSafeIconSrc,
    withIconMediaType
} from '../../../utils/icon-value.util';
/* ------------------------------------------------------------------------------------------------------------------ */

let uniqueIconUploadId = 0;

/** Picks one image for an icon field; the value is its data URI, or null for no icon. */
@Component({
    selector: 'app-icon-upload',
    templateUrl: './icon-upload.component.html',
    styleUrls: ['./icon-upload.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush,
    imports: [CoreModule, IconValueComponent],
    providers: [
        {
            provide: NG_VALUE_ACCESSOR,
            useExisting: forwardRef(() => IconUploadComponent),
            multi: true
        }
    ]
})
export class IconUploadComponent implements ControlValueAccessor {

    /** Id of the file input, so an outer label can point at it. */
    public readonly inputId = input(`app-icon-upload-${++uniqueIconUploadId}`);

    /** Field label; names the preview and the buttons for screen readers. */
    public readonly label = input('');

    public readonly invalid = input(false);

    /** Ids of outer messages about this field, e.g. its required error. */
    public readonly describedBy = input('');

    public readonly acceptAttribute = ICON_ACCEPT_ATTRIBUTE;

    public readonly value = signal<string | null>(null);
    public readonly disabled = signal(false);
    public readonly reading = signal(false);
    public readonly error = signal('');

    /** A stored value the browser cannot show is still kept, so it is counted as an icon. */
    public readonly hasIcon = computed(() => !!this.value());
    public readonly preview = computed(() => toSafeIconSrc(this.value()));

    public readonly uploadText = computed(() => this.hasIcon() ? 'Replace icon' : 'Upload icon');
    public readonly uploadAriaLabel = computed(() => this.withLabel(this.uploadText()));
    public readonly removeAriaLabel = computed(() => this.withLabel('Remove icon'));

    public readonly descriptionIds = computed(() => {
        const ids = [`${this.inputId()}-hint`];

        if (this.error()) {
            ids.push(`${this.inputId()}-error`);
        }

        if (this.describedBy()) {
            ids.push(this.describedBy());
        }

        return ids.join(' ');
    });

    private readonly uploadButton = viewChild<string, ElementRef<HTMLElement>>('uploadButton', { read: ElementRef });

    private onChange: (value: string | null) => void = () => {};
    private onTouched: () => void = () => {};
    private readRequest = 0;
    private destroyed = false;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        inject(DestroyRef).onDestroy(() => this.destroyed = true);
    }

/* --------------------------------------------- CONTROL VALUE ACCESSOR --------------------------------------------- */

    public writeValue(value: unknown): void {
        this.readRequest++;
        this.reading.set(false);
        this.error.set('');
        this.value.set(typeof value === 'string' && value ? value : null);
    }

    public registerOnChange(fn: (value: string | null) => void): void {
        this.onChange = fn;
    }

    public registerOnTouched(fn: () => void): void {
        this.onTouched = fn;
    }

    public setDisabledState(isDisabled: boolean): void {
        this.disabled.set(isDisabled);
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public async onFilePicked(fileInput: HTMLInputElement): Promise<void> {
        const file = fileInput.files?.item(0) ?? null;

        // Lets the same file be picked again after a removal or a refusal.
        fileInput.value = '';
        this.onTouched();

        if (!file) {
            return;
        }

        const problem = iconFileProblem(file);
        const mediaType = iconUploadMediaType(file);

        if (problem || !mediaType) {
            // A refusal also cancels a read that is still running.
            this.readRequest++;
            this.reading.set(false);
            this.error.set(problem);
            return;
        }

        const request = ++this.readRequest;

        this.error.set('');
        this.reading.set(true);

        try {
            const dataUrl = withIconMediaType(await readFileAsDataUrl(file), mediaType);
            const imageProblem = await iconImageProblem(dataUrl);

            if (!this.isCurrent(request)) {
                return;
            }

            if (imageProblem) {
                this.error.set(imageProblem);
            } else {
                this.updateValue(dataUrl);
            }
        } catch {
            if (this.isCurrent(request)) {
                this.error.set('The image could not be read. Choose another file.');
            }
        } finally {
            if (this.isCurrent(request)) {
                this.reading.set(false);
            }
        }
    }


    public remove(): void {
        this.readRequest++;
        this.reading.set(false);
        this.error.set('');
        this.updateValue(null);
        this.onTouched();

        // The remove button disappears, so focus moves to the one that stays.
        this.uploadButton()?.nativeElement.querySelector('button')?.focus();
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private updateValue(value: string | null): void {
        this.value.set(value);
        this.onChange(value);
    }


    private isCurrent(request: number): boolean {
        return !this.destroyed && request === this.readRequest;
    }


    private withLabel(action: string): string {
        return this.label() ? `${action}: ${this.label()}` : action;
    }
}
