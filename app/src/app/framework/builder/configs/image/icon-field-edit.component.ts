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
import { ChangeDetectionStrategy, Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { ReactiveFormsModule, UntypedFormControl, Validators } from '@angular/forms';
import { ReplaySubject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

import { NgbTooltipModule } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
import { LayoutModule } from 'src/app/layout/layout.module';
import { CopyService } from 'src/app/core/services/copy.service';
import { IconUploadComponent } from 'src/app/core/components/base/icon-upload/icon-upload.component';
import { ValidationService } from 'src/app/framework/builder/services/validation.service';
import { FieldIdentifierValidationService } from 'src/app/framework/builder/services/field-identifier-validation.service';
import { reservedIdentifierPrefixValidator } from 'src/app/layout/validators/reserved-identifier-prefix-validator';

import { ConfigEditBaseComponent } from '../config.edit';
import { IdentifierHintComponent } from '../identifier-hint/identifier-hint.component';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-icon-field-edit',
    templateUrl: './icon-field-edit.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush,
    imports: [ReactiveFormsModule, NgbTooltipModule, CoreModule, LayoutModule, IdentifierHintComponent, IconUploadComponent]
})
export class IconFieldEditComponent extends ConfigEditBaseComponent implements OnInit, OnDestroy {

    private static instances = 0;

    private readonly validationService = inject(ValidationService);
    private readonly fieldIdentifierValidation = inject(FieldIdentifierValidationService);
    private readonly copyService = inject(CopyService);

    protected subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    public readonly controlId = `icon-field-edit-${ ++IconFieldEditComponent.instances }`;

    public requiredControl = new UntypedFormControl(false);
    public hideFieldControl = new UntypedFormControl(false);
    public nameControl = new UntypedFormControl('', [Validators.required, reservedIdentifierPrefixValidator()]);
    public labelControl = new UntypedFormControl('', Validators.required);
    public descriptionControl = new UntypedFormControl(undefined);
    public valueControl = new UntypedFormControl(null);

    public readonly isDuplicate = signal(false);

    private initialName: string;
    private identifierInitialValue: string;
    private priorName: string;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        super();
    }


    public ngOnInit(): void {
        this.form.addControl('required', this.requiredControl);
        this.form.addControl('hideField', this.hideFieldControl);
        this.form.addControl('name', this.nameControl);
        this.form.addControl('label', this.labelControl);
        this.form.addControl('description', this.descriptionControl);
        this.form.addControl('value', this.valueControl);

        this.disableControlOnEdit(this.nameControl);
        this.patchData(this.data, this.form);
        this.hideFieldControl.setValue(!!this.hiddenStatus, { emitEvent: false });

        this.initialName = this.nameControl.value;
        this.identifierInitialValue = this.nameControl.value;

        this.registerFieldChangeListeners();
        this.reportValidity();
    }


    public ngOnDestroy(): void {
        if (this.identifierInitialValue !== this.nameControl.value) {
            this.validationService.updateFieldValidityOnDeletion(this.identifierInitialValue);
        }

        this.subscriber.next();
        this.subscriber.complete();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onHideFieldToggled(checked: boolean): void {
        this.hideFieldControl.setValue(checked);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public async copyIdentifier(): Promise<void> {
        await this.copyService.copyWithFeedback(this.nameControl.value, 'icon field identifier');
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private registerFieldChangeListeners(): void {
        const controls: Array<[UntypedFormControl, string]> = [
            [this.requiredControl, 'required'],
            [this.hideFieldControl, 'hideField'],
            [this.nameControl, 'name'],
            [this.labelControl, 'label'],
            [this.descriptionControl, 'description'],
            [this.valueControl, 'value']
        ];

        for (const [control, inputName] of controls) {
            control.valueChanges
                .pipe(takeUntil(this.subscriber))
                .subscribe(value => this.onFieldChange(value, inputName));
        }
    }


    private onFieldChange(value: unknown, inputName: string): void {
        if (inputName === 'name' && !this.acceptName(value as string)) {
            return;
        }

        this.toggleOtherControls(false);

        if (inputName === 'name' && this.initialName !== value) {
            this.priorName = this.initialName;
        }

        this.fieldChanges$.next({
            newValue: value,
            inputName,
            fieldName: this.nameControl.value,
            previousName: this.initialName,
            elementType: 'icon'
        });

        if (inputName === 'name') {
            this.initialName = this.nameControl.value;
        }

        this.reportValidity();
    }


    /** A duplicate identifier locks the other settings until it is made unique again. */
    private acceptName(name: string): boolean {
        const duplicate = this.fieldIdentifierValidation.isDuplicate(name) && name !== this.priorName;

        this.isDuplicate.set(duplicate);

        if (duplicate) {
            this.priorName = this.initialName;
            this.toggleOtherControls(true);
            this.fieldChanges$.next({ isDuplicate: true });
            this.validationService.setIsValid(this.identifierInitialValue, false);
        }

        return !duplicate;
    }


    private toggleOtherControls(disable: boolean): void {
        const controls = [
            this.requiredControl,
            this.hideFieldControl,
            this.labelControl,
            this.descriptionControl,
            this.valueControl
        ];

        for (const control of controls) {
            if (disable) {
                control.disable({ emitEvent: false });
            } else if (!this.isReadOnly) {
                control.enable({ emitEvent: false });
            }
        }
    }


    private reportValidity(): void {
        const valid = this.nameControl.disabled ? this.labelControl.valid : this.form.valid;

        this.validationService.setIsValid(this.identifierInitialValue, valid && !this.isDuplicate());
    }
}
