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
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { ReactiveFormsModule } from '@angular/forms';

import { ACCESS_OPERATIONS, ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { CoreModule } from 'src/app/core/core.module';
import {
    RULE_WIZARD_DROPDOWN_HOST,
    RULE_WIZARD_OPERATION_ICONS,
    RULE_WIZARD_TYPE_CHOICES,
    RuleWizardStep
} from '../../models/rule-wizard.model';
import { SCOPE_ROLE_OPERATION_HINTS } from '../../models/scope-role.model';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
import { RuleWizardChoiceGroupComponent } from '../rule-wizard-choice-group/rule-wizard-choice-group.component';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Chooses what members may do and on which Types. */
@Component({
    selector: 'app-rule-wizard-access-step',
    imports: [CoreModule, ReactiveFormsModule, RuleWizardChoiceGroupComponent],
    templateUrl: './rule-wizard-access-step.component.html',
    styleUrls: ['./rule-wizard-access-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardAccessStepComponent {
    private readonly state = inject(RuleWizardStateService);

    public readonly form = this.state.form;
    public readonly typeOptions = this.state.typeOptions;
    public readonly dropdownHost = RULE_WIZARD_DROPDOWN_HOST;
    public readonly operations = ACCESS_OPERATIONS;
    public readonly operationLabels = ACCESS_OPERATION_LABELS;
    public readonly operationHints = SCOPE_ROLE_OPERATION_HINTS;
    public readonly operationIcons = RULE_WIZARD_OPERATION_ICONS;
    public readonly typeChoices = RULE_WIZARD_TYPE_CHOICES;

    public readonly selectedOperations = computed(() => {
        this.state.formVersion();

        return this.form.controls.operations.value;
    });

    public readonly allTypes = computed(() => {
        this.state.formVersion();

        return this.form.controls.allTypes.value;
    });

    public readonly typesHint = computed(() => {
        this.state.formVersion();

        return `${this.form.controls.types.value.length} of ${this.typeOptions().length} Types selected.`;
    });

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onOperationChange(operation: AccessOperation, checked: boolean): void {
        this.state.setOperation(operation, checked);
    }


    public onTypeCoverageChange(allTypes: boolean): void {
        this.form.controls.allTypes.setValue(allTypes);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public operationsError(): string {
        return this.state.wasAttempted(RuleWizardStep.Access) && !this.selectedOperations().length
            ? 'Select at least one operation.'
            : '';
    }


    public typesError(): string {
        this.state.formVersion();
        const { allTypes, types } = this.form.getRawValue();

        return this.state.wasAttempted(RuleWizardStep.Access) && !allTypes && !types.length
            ? 'Select at least one Type.'
            : '';
    }
}
