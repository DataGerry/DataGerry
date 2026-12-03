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
import { Component, OnInit, Input, ChangeDetectionStrategy } from '@angular/core';
import { UntypedFormControl, UntypedFormGroup, Validators } from '@angular/forms';
import { Subscription } from 'rxjs';

import { DocapiService, checkDocTemplateExistsValidator } from '../../services/docapi.service';

import { CmdbMode } from '../../../../framework/modes.enum';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-docapi-builder-settings-step',
    templateUrl: './docapi-builder-settings-step.component.html',
    styleUrls: ['./docapi-builder-settings-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class DocapiBuilderSettingsStepComponent implements OnInit {
    @Input()
    set preData(data: any) {
        if (data !== undefined) {
            this.settingsForm?.patchValue(data);
        }
    }

    @Input() public mode: CmdbMode;
    public modes = CmdbMode;
    public settingsForm: UntypedFormGroup;
    private labelSubscription?: Subscription;

/* -------------------------------------------------- GETTER/SETTER ------------------------------------------------- */

    public get name(): UntypedFormControl {
        return this.settingsForm.get('name') as UntypedFormControl;
    }


    public get label(): UntypedFormControl {
        return this.settingsForm.get('label') as UntypedFormControl;
    }

/* ------------------------------------------------------------------------------------------------------------------ */
/*                                                     LIFE CYCLE                                                     */
/* ------------------------------------------------------------------------------------------------------------------ */

    constructor(private docapiService: DocapiService) {
        this.settingsForm = new UntypedFormGroup({
            name: new UntypedFormControl('', Validators.required),
            label: new UntypedFormControl('', [Validators.required, Validators.pattern(/\S/)]),
            description: new UntypedFormControl(''),
            active: new UntypedFormControl(true)
        });
    }


    ngOnInit() {
        if (this.mode === CmdbMode.Create) {
            this.settingsForm?.get('name')?.setAsyncValidators(checkDocTemplateExistsValidator(this.docapiService));

            this.labelSubscription = this.settingsForm?.get('label')?.valueChanges?.subscribe(value => {
                this.settingsForm?.get('name')?.setValue(value?.replace(/ /g, '-')?.toLowerCase());
                const newValue = this.settingsForm?.get('name')?.value;
                this.settingsForm?.get('name')?.setValue(newValue?.replace(/[^a-z0-9 \-]/gi, '')?.toLowerCase());
                this.settingsForm?.get('name')?.markAsDirty({ onlySelf: true });
                this.settingsForm?.get('name')?.markAsTouched({ onlySelf: true });
            });
        } else if (this.mode === CmdbMode.Edit) {
            this.settingsForm?.markAllAsTouched();
        }
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Once the template is saved its name is fixed and no longer has to be unique against itself. */
    public lockName(): void {
        this.labelSubscription?.unsubscribe();
        this.name.clearAsyncValidators();
        this.name.updateValueAndValidity();
    }
}
