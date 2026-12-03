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
import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { UntypedFormControl, Validators } from '@angular/forms';
import { reservedIdentifierPrefixValidator } from '../../../../layout/validators/reserved-identifier-prefix-validator';

import { ReplaySubject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

import { ValidationService } from 'src/app/framework/builder/services/validation.service';
import { CopyService } from '../../../../core/services/copy.service';

import { ConfigEditBaseComponent } from '../config.edit';
import { FieldIdentifierValidationService } from 'src/app/framework/builder/services/field-identifier-validation.service';
/* ------------------------------------------------------------------------------------------------------------------ */
@Component({
    selector: 'cmdb-check-field-edit',
    templateUrl: './check-field-edit.component.html',
    styleUrls: ['./check-field-edit.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class CheckFieldEditComponent extends ConfigEditBaseComponent implements OnInit {

    // Component un-subscriber
    protected subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    public nameControl: UntypedFormControl = new UntypedFormControl('', [Validators.required, reservedIdentifierPrefixValidator()]);
    public labelControl: UntypedFormControl = new UntypedFormControl('', Validators.required);
    public descriptionControl: UntypedFormControl = new UntypedFormControl('');
    public valueControl: UntypedFormControl = new UntypedFormControl(false);
    public helperTextControl: UntypedFormControl = new UntypedFormControl('');
    public hideFieldControl: UntypedFormControl = new UntypedFormControl(false);

    private initialValue: string;
    isValid$: boolean = false;
    private identifierInitialValue: string;
    private priorValue: string | boolean; // To store the value before the previous change

    isDuplicate$: boolean = false;

    /* ------------------------------------------------------------------------------------------------------------------ */
    /*                                                     LIFE CYCLE                                                     */
    /* ------------------------------------------------------------------------------------------------------------------ */

    constructor(
        private validationService: ValidationService, 
        private fieldIdentifierValidation: FieldIdentifierValidationService,
        private copyService: CopyService
    ) {
        super();
    }


    public ngOnInit(): void {
        this.data.options = [{
            name: 'option-1',
            label: 'Option 1'
        }];

        this.form.addControl('name', this.nameControl);
        this.form.addControl('label', this.labelControl);
        this.form.addControl('description', this.descriptionControl);
        this.form.addControl('value', this.valueControl);
        this.form.addControl('helperText', this.helperTextControl);
        this.form.addControl('hideField', this.hideFieldControl);

        this.disableControlOnEdit(this.nameControl);
        this.patchData(this.data, this.form);

        this.initialValue = this.nameControl.value;
        this.identifierInitialValue = this.nameControl.value;

        if (this.hiddenStatus) {
            this.hideFieldControl.setValue(true);
        }


        // Initialize only once
        if (!this.identifierInitialValue) {
            this.identifierInitialValue = this.nameControl.value;
        }

        // Reactive replacement for the removed (ngModelChange) template bindings
        this.registerFieldChangeListeners();

        this.isValid$ = this.form.valid;

        // Subscribe to form status changes and update isValid$ based on form validity
        this.form.statusChanges.subscribe(() => {
            this.isValid$ = this.form.valid;
        });
    }

    public ngOnDestroy(): void {
        //   When moving a field, if the identifier changes, delete the old one and add the new one.
        if (this.identifierInitialValue != this.nameControl.value) {
            this.validationService.updateFieldValidityOnDeletion(this.identifierInitialValue);
        }
        this.subscriber?.next();
        this.subscriber?.complete();
    }

    /* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */


    // /**
    //  * Handles input changes for the field and emits changes through fieldChanges$.
    //  * Updates the initial value if the input type is 'name' and triggers validation after a delay.
    //  * @param event - The input event value.
    //  * @param type - The type of the input field being changed.
    //  */
    // onInputChange(event: any, type: string) {
    //     this.fieldChanges$.next({
    //         "newValue": event,
    //         "inputName": type,
    //         "fieldName": this.nameControl.value,
    //         "previousName": this.initialValue,
    //         "elementType": "checkbox"
    //     });

    //     if (type == "name") {
    //         this.initialValue = this.nameControl.value;
    //     }

    //     setTimeout(() => {
    //         this.validationService.setIsValid(this.identifierInitialValue, this.isValid$);
    //         this.isValid$ = true;
    //     });
    // }


    /**
     * Handles input changes for the field and emits changes through fieldChanges$.
     * Updates the initial value if the input type is 'name' and triggers validation after a delay.
     * @param event - The input event value.
     * @param type - The type of the input field being changed.
     */
    onInputChange(event: any, type: string) {
        // Handle boolean event type
        if (typeof event === 'boolean') {
            this.handleFieldChange(event, type);
            return;
        }

        if (type === 'name') {
            // Check for duplicates
            this.isDuplicate$ = this.fieldIdentifierValidation.isDuplicate(event);

            if (!this.isDuplicate$) {
                this.toggleFormControls(false);
                this.handleFieldChange(event, type);
            }
            else if (event === this.priorValue) {
                this.isDuplicate$ = false
                this.toggleFormControls(false);
                this.handleFieldChange(event, type);
            }
            else {
                this.priorValue = this.initialValue
                this.toggleFormControls(true);
                this.fieldChanges$.next({ "isDuplicate": true });
            }
        } else {
            this.toggleFormControls(false);
            this.handleFieldChange(event, type);
        }

        // Perform validation after a slight delay
        setTimeout(() => {
            this.validationService.setIsValid(this.identifierInitialValue, this.isValid$);
            this.isValid$ = true;
        });
    }


    /**
     * Handles changes to the form fields and notifies listeners of the change event.
     * Updates the initial value if the field type is 'name' and triggers field change notifications.
     * @param event - The new value of the field after change.
     * @param type - The type of field being changed (e.g., 'name').
     */
    private handleFieldChange(event: any, type: string): void {
        // Update previousPreviousValue before changing the initialValue
        if (type === 'name' && this.initialValue !== event) {
            this.priorValue = this.initialValue;
        }

        // Notify field changes
        this.fieldChanges$.next({
            "newValue": event,
            "inputName": type,
            "fieldName": this.nameControl.value,
            "previousName": this.initialValue,
            "elementType": "checkbox"
        });

        // Update the initial value if the type is 'name'
        if (type === 'name') {
            this.initialValue = this.nameControl.value;
        }
    }

    /**
     * Subscribes to each control's value changes so field edits are propagated,
     * replacing the deprecated (ngModelChange) bindings paired with the reactive formControl.
     */
    private registerFieldChangeListeners(): void {
        const controls: Array<[UntypedFormControl, string]> = [
            [this.nameControl, 'name'],
            [this.labelControl, 'label'],
            [this.descriptionControl, 'description'],
            [this.helperTextControl, 'helperText'],
            [this.valueControl, 'value'],
            [this.hideFieldControl, 'hideField']
        ];

        controls.forEach(([control, type]) => {
            control.valueChanges
                .pipe(takeUntil(this.subscriber))
                .subscribe(value => this.onInputChange(value, type));
        });
    }


    /**
     * Toggles the enabled or disabled state of the form controls based on the `disable` parameter.
     * If `disable` is true, the form controls are disabled; otherwise, they are enabled.
     * `emitEvent: false` keeps these programmatic toggles from re-triggering the value change listeners.
     * @param disable - A boolean value determining whether to disable or enable the form controls.
     */
    private toggleFormControls(disable: boolean) {
        // Disable or enable form controls based on the value of `disable`
        if (disable) {
            this.labelControl.disable({ emitEvent: false });
            this.descriptionControl.disable({ emitEvent: false });
            this.valueControl.disable({ emitEvent: false });
            this.helperTextControl.disable({ emitEvent: false });
            this.hideFieldControl.disable({ emitEvent: false });
        } else {
            this.labelControl.enable({ emitEvent: false });
            this.descriptionControl.enable({ emitEvent: false });
            this.valueControl.enable({ emitEvent: false });
            this.helperTextControl.enable({ emitEvent: false });
            this.hideFieldControl.enable({ emitEvent: false });
        }
    }

    /**
     * Copies the current field identifier to clipboard
     */
    public async copyIdentifier(): Promise<void> {
        await this.copyService.copyWithFeedback(this.nameControl.value, 'checkbox field identifier');
    }
}
